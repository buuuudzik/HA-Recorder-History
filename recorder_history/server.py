"""Serve the dashboard through Supervisor ingress."""

import re
import json
import logging
import secrets
import sqlite3
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from concurrent.futures import ThreadPoolExecutor, wait
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from database import DatabaseError, RequestError, from_options
from ha_recorder import get_entity_directory, read_entity_state
from inventory import Inventory
from jobs import History, JobCancelled, JobControl
from maintenance import Repack, database_size
from recorder import CleanupPreviews, ENTITY_ID, OPERATIONS, entity_extrema, expand_entities, run
from schedules import Schedules

def app_version():
    try:
        config = Path(__file__).with_name("config.yaml").read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r"""^version:[ \t]*["']?([\w.+-]+)""", config, re.MULTILINE)
    return match[1] if match else None


VERSION = app_version()
WEB = Path(__file__).with_name("web")
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/i18n.js": ("i18n.js", "text/javascript"),
          "/summary.js": ("summary.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
INGRESS_IP = "172.30.32.2"


class Server(ThreadingHTTPServer):
    def __init__(self, address, backend, cleanup, history_path, ingress_ip=INGRESS_IP, options=None):
        self.history = History(history_path)
        self.schedules = Schedules(self.history)
        self.inventory = Inventory(self.history, backend)
        self.repack = Repack(backend, cleanup, options or {})
        super().__init__(address, Handler)
        self.backend = backend
        self.cleanup = cleanup
        self.language = (options or {}).get("language", "auto")
        self.ingress_ip = ingress_ip
        self.secret = secrets.token_bytes(32)
        self.previews = CleanupPreviews(Path(history_path).parent)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.lock = threading.RLock()
        self.active_job = None
        self.jobs = {}
        self.schedule_stop = threading.Event()
        self.schedule_thread = threading.Thread(target=self.run_schedules, daemon=True)
        self.schedule_thread.start()

    def schedule_overview(self):
        with self.lock:
            schedules = self.schedules.list()
            queue = self.schedules.queue()
            paused = self.schedules.paused()
        measurements = self.inventory.measurements(item["scope"]["entities"] for item in schedules)
        return {"schedules": [{**item, "measurement": measurements.get(item["scope"]["entities"])}
                              for item in schedules], "queue": queue, "paused": paused}

    def launch_schedule(self, schedule, queue_id=None, all_history=False, current_year=False, preview=False):
        payload = {**schedule["scope"], "direct": not preview, "schedule_name": schedule["name"],
                   "schedule_id": schedule.get("id"), "schedule_preview": preview}
        days = payload.get("keep_days", 0)
        use_all = payload.pop("all_history", False) or all_history
        if use_all and payload["operation"] != "simplify":
            raise RequestError("scheduleAllSimplifyOnly")
        if payload["operation"] == "simplify":
            now = time.time()
            if "previous_delta" in payload or current_year:
                zone = ZoneInfo(schedule["rule"]["timezone"])
                year = datetime.fromtimestamp(now, zone).year
                payload["year_start"] = datetime(year, 1, 1, tzinfo=zone).timestamp()
                if current_year:
                    payload["current_year"] = True
                    payload["year_end"] = datetime(year + 1, 1, 1, tzinfo=zone).timestamp()
            if days and not use_all:
                payload["end"] = now - days * 86400
            elif not current_year:
                payload["all_history"] = True
        return self.submit(payload, queue_id)

    def dispatch_schedule(self):
        if not self.cleanup:
            return None
        with self.lock:
            if self.schedules.paused():
                return None
            active = self.get_active()
            self.schedules.collect_due(time.time(), active.schedule_id if active else None,
                                       active.current_year if active else False)
            if active is None:
                entry = self.schedules.head()
                if entry:
                    return self.launch_schedule(*entry)
        return None

    def run_schedules(self):
        while not self.schedule_stop.wait(5):
            try:
                self.dispatch_schedule()
            except (RequestError, sqlite3.Error):
                logging.exception("Could not start a scheduled cleanup")

    def request_schedule_run(self, schedule, all_history=False, current_year=False):
        active = self.get_active()
        paused = self.schedules.paused()
        if not paused:
            self.schedules.collect_due(time.time(), active.schedule_id if active else None,
                                       active.current_year if active else False)
        queued_id = self.schedules.request(schedule, active.schedule_id if active else None, all_history,
                                            current_year, active.current_year if active else False)
        if queued_id is None:
            return {"skipped": True}
        if active is None and not paused:
            entry = self.schedules.head()
            if entry and entry[1] == queued_id:
                return {"job": self.launch_schedule(*entry)}
        return {"queued": True, "paused": True} if paused else {"queued": True}

    def schedule_action(self, payload):
        action = payload.get("action")
        with self.lock:
            if action in ("pause_all", "resume_all"):
                if action == "resume_all" and not self.cleanup:
                    raise RequestError("cleanupForbidden")
                self.schedules.set_paused(action == "pause_all")
                return {"paused": action == "pause_all"}
            if action in ("queue_remove", "queue_prioritize", "queue_normal"):
                self.schedules.update_queue(payload.get("queue_id"), action)
                return {}
            if action == "save":
                if not self.cleanup:
                    raise RequestError("cleanupForbidden")
                if "run_now" in payload and type(payload["run_now"]) is not bool:
                    raise RequestError("invalidData")
                schedule = self.schedules.save(payload)
                response = {"schedule": schedule}
                if payload.get("run_now"):
                    try:
                        response.update(self.request_schedule_run(schedule))
                    except RequestError as error:
                        response["run_error"] = str(error)
                    except sqlite3.Error:
                        logging.exception("Could not request the run after saving schedule %s", schedule["id"])
                        response["run_error"] = "historyError"
                return response
            if action == "test_draft":
                scope = self.schedules.cleanup_scope(payload.get("scope"))
                zone = payload.get("timezone")
                try:
                    if not isinstance(zone, str):
                        raise ValueError
                    ZoneInfo(zone)
                except (ValueError, ZoneInfoNotFoundError):
                    raise RequestError("invalidSchedule") from None
                draft = {"scope": scope, "rule": {"timezone": zone}, "name": ""}
                return {"job": self.launch_schedule(draft, preview=True)}
            schedule = self.schedules.get(payload.get("id"))
            current_year = action in ("run_current", "test_current")
            if current_year and schedule["scope"]["operation"] != "simplify":
                raise RequestError("invalidSchedule")
            if action in ("test", "test_current"):
                return {"job": self.launch_schedule(schedule, current_year=current_year, preview=True)}
            if action in ("run", "run_all", "run_current"):
                if not self.cleanup:
                    raise RequestError("cleanupForbidden")
                all_history = action == "run_all"
                if all_history and schedule["scope"]["operation"] != "simplify":
                    raise RequestError("scheduleAllSimplifyOnly")
                return self.request_schedule_run(schedule, all_history, current_year)
            if action in ("pause", "resume"):
                if action == "resume" and not self.cleanup:
                    raise RequestError("cleanupForbidden")
                self.schedules.enable(schedule, action == "resume")
            elif action == "clear":
                self.schedules.clear(schedule)
            elif action == "delete":
                self.schedules.delete(schedule)
            elif action == "cancel":
                job = self.get_active()
                if not job or job.schedule_id != schedule["id"] or not job.cancel():
                    raise RequestError("scheduleNoActive")
            else:
                raise RequestError("invalidSchedule")
            return {}

    def verify_request(self, request, client_address):
        return client_address[0] == self.ingress_ip

    def submit(self, payload, queue_id=None):
        operation = payload.get("operation")
        if operation not in (*OPERATIONS, "inventory", "repack"):
            raise RequestError("invalidOperation")
        if payload.get("direct") is True and (not self.cleanup or operation not in ("simplify", "remove", "purge")):
            raise RequestError("cleanupForbidden")
        with self.lock:
            now = time.monotonic()
            self.jobs = {key: entry for key, entry in self.jobs.items()
                         if not entry[1].done() or now - entry[0] < 3600}
            if self.active_job and not self.active_job[1].done():
                raise RequestError("jobBusy")
            job = JobControl(secrets.token_urlsafe(24), operation, "token" in payload or payload.get("direct") is True or operation == "repack",
                             self.backend.name,
                             pausable=operation == "inventory" and payload.get("mode") in ("all", "missing", "filtered"),
                             scannable=operation == "inventory" and payload.get("mode") in ("all", "missing", "single", "filtered"))
            job.current_year = payload.get("current_year") is True
            job.schedule_id = payload.get("schedule_id")
            job.schedule_name = payload.get("schedule_name")
            if job.schedule_id:
                job.schedule_scope = {key: payload[key] for key in ("entities", "delta", "keep_days", "all_history")
                                      if key in payload}
            self.history.start(job, payload, queue_id)
            if len(self.jobs) >= 32:
                del self.jobs[next(iter(self.jobs))]
            future = self.worker.submit(self.execute_job, job, payload)
            self.active_job = job, future
            self.jobs[job.id] = now, future
            return job.id

    def refresh_entity(self, entity):
        if not isinstance(entity, str) or not ENTITY_ID.fullmatch(entity):
            raise RequestError("invalidEntities")
        for attempt in range(2):
            with self.lock:
                job, future = self.active_job or (None, None)
                if not future or future.done():
                    job_id = self.submit({"operation": "inventory", "mode": "single", "entities": entity})
                    return {"job": job_id, "queued": False, "active": self.active_job[0].snapshot()}
                if job.prioritize_entity(entity):
                    return {"job": job.id, "queued": True, "active": job.snapshot()}
                if attempt or not job.scannable or job.cancelled.is_set():
                    break
            # An inventory can finish between a click and the request reaching this worker.
            wait([future], timeout=1)
        raise RequestError("jobBusy")

    def execute_job(self, job, payload):
        logging.info("Job %s: %s (apply=%s, backend=%s) started; opening database session",
                     job.id, job.operation, job.applying, job.backend)
        status, result, error, detail = "completed", None, None, None
        try:
            job.check()
            self.previews.expire()
            if job.operation == "inventory":
                result = self.inventory.run(payload, job)
            elif job.operation == "repack":
                result = self.repack.run(payload, job)
            else:
                schedule_test = payload.get("schedule_preview") is True and not job.applying
                result = run(self.backend, payload, self.secret, self.cleanup and not schedule_test,
                             job, None if schedule_test else self.previews)
                if schedule_test:
                    result.pop("token", None)
            result["duration"] = time.monotonic() - job.started_monotonic
            if result.get("queued"):
                status = "queued"
            if result.get("maintenance_error"):
                status = "partial"
            if result.get("cleanup_error"):
                status = "partial"
                logging.warning("Job %s: cleanup stopped after %s/%s confirmed deletions (%s %s)",
                                job.id, result["deleted"], result["total"],
                                result["cleanup_error"], result["detail"] or "")
            return result
        except JobCancelled:
            status, error = "cancelled", "jobCancelled"
            raise
        except RequestError as exc:
            status, error = "failed", str(exc)
            raise
        except DatabaseError as exc:
            status, error, detail = "failed", "databaseError", str(exc)
            logging.warning("Job %s: database error during %s (%s)", job.id, job.stage, detail)
            raise
        except Exception:
            status, error = "failed", "operationError"
            logging.exception("Job %s: unexpected failure", job.id)
            raise
        finally:
            logging.info("Job %s: %s after %.2fs (%s)", job.id, status,
                         time.time() - job.started, detail or error or job.operation)
            try:
                self.history.end(job.id, status, result, error, detail)
            except sqlite3.Error:
                logging.exception("Job %s: failed to save history", job.id)

    def get_active(self):
        with self.lock:
            if self.active_job and not self.active_job[1].done():
                return self.active_job[0]
            return None

    def server_close(self):
        if hasattr(self, "worker"):
            self.schedule_stop.set()
            self.schedule_thread.join()
            job = self.get_active()
            if job:
                job.cancel()
            self.worker.shutdown()
            self.previews.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    def send_content(self, status, mime, content):
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'self'; object-src 'none'")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, payload):
        self.send_content(status, "application/json", json.dumps(payload, ensure_ascii=False).encode())

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        if path in ASSETS:
            filename, mime = ASSETS[path]
            self.send_content(200, mime, (WEB / filename).read_bytes())
        elif path == "/api/version":
            self.send_json(200, {"version": VERSION})
        elif path == "/api/config":
            self.send_json(200, {"cleanup": self.server.cleanup, "language": self.server.language})
        elif path == "/api/schedules":
            self.send_json(200, self.server.schedule_overview())
        elif path == "/api/entity-names":
            self.send_json(200, {**get_entity_directory(), "entities": self.server.inventory.entity_ids()})
        elif path == "/api/easy-candidates":
            try:
                self.send_json(200, {"coverage": self.server.inventory.coverage(),
                                     "largest": self.server.inventory.largest_measurements()})
            except sqlite3.Error:
                self.send_json(503, {"error": "historyError"})
        elif path == "/api/entity-state":
            self.entity_state(url.query)
        elif path == "/api/repack-disk-history":
            params = parse_qs(url.query)
            try:
                start, end = (float(params.get(key, [""])[0]) for key in ("start", "end"))
                self.send_json(200, {"series": self.server.repack.disk_history(start, end, params.get("data") == ["1"])})
            except ValueError as error:
                self.send_json(400, {"error": str(error) if isinstance(error, RequestError) else "invalidRange"})
            except DatabaseError as error:
                self.send_json(503, {"error": "databaseError", "detail": str(error)})
        elif path == "/api/repack-reclaimable":
            try:
                self.send_json(200, {"bytes": self.server.repack.reclaimable_space()})
            except DatabaseError as error:
                self.send_json(503, {"error": "databaseError", "detail": str(error)})
        elif path == "/api/repack":
            try:
                self.send_json(200, self.server.repack.space(table=parse_qs(url.query).get("table", [None])[0]))
            except RequestError as error:
                self.send_json(400, {"error": str(error)})
            except DatabaseError as error:
                self.send_json(503, {"error": "databaseError", "detail": str(error)})
        elif path == "/api/active":
            try:
                with self.server.lock:
                    job = self.server.get_active()
                    counts = self.server.schedules.queued_by_entity()
                self.send_json(200, {"active": job.snapshot() if job else None, "scheduled_queue": counts})
            except sqlite3.Error:
                self.send_json(503, {"error": "historyError"})
        elif path == "/api/inventory":
            self.inventory_result(url.query)
        elif path == "/api/inventory/extrema":
            self.inventory_extrema(url.query)
        elif path == "/api/inventory/summary":
            self.inventory_summary()
        elif path == "/api/history" or path.startswith("/api/history/"):
            self.history_result(path, url.query)
        elif path.startswith("/api/jobs/"):
            self.job_result(path.removeprefix("/api/jobs/"))
        else:
            self.send_json(404, {"error": "notFound"})

    def entity_state(self, query):
        entity = parse_qs(query).get("entity", [""])[0]
        if not ENTITY_ID.fullmatch(entity):
            self.send_json(400, {"error": "invalidEntities"})
            return
        try:
            snapshot = read_entity_state(entity)
        except (OSError, ValueError):
            self.send_json(503, {"error": "purgeUnavailable"})
            return
        state = snapshot.get("state") if isinstance(snapshot, dict) else None
        attributes = snapshot.get("attributes") if isinstance(snapshot, dict) else None
        unit = attributes.get("unit_of_measurement") if isinstance(attributes, dict) else None
        self.send_json(200, {"state": state if isinstance(state, str) else None,
                             "unit": unit if isinstance(unit, str) else None})

    def inventory_extrema(self, query):
        params = parse_qs(query)
        try:
            entity = params.get("entity", [""])[0]
            start = float(params.get("start", [""])[0])
            end = float(params.get("end", [""])[0])
            self.send_json(200, entity_extrema(self.server.backend, entity, start, end))
        except ValueError as error:
            self.send_json(400, {"error": str(error) if isinstance(error, RequestError) else "invalidRange"})
        except DatabaseError as error:
            logging.warning("Could not read entity min/max (%s)", error)
            self.send_json(503, {"error": "databaseError", "detail": str(error)})

    def inventory_summary(self):
        try:
            summary = self.server.inventory.summary()
        except sqlite3.Error:
            logging.exception("Could not read inventory summary")
            self.send_json(503, {"error": "historyError"})
            return
        summary["backend"] = self.server.backend.name
        try:
            summary["database_bytes"] = database_size(self.server.backend)
        except (RequestError, DatabaseError) as error:
            logging.warning("Could not measure Recorder database size (%s)", error)
            summary["database_bytes"] = None
        self.send_json(200, summary)

    def inventory_result(self, query):
        params = parse_qs(query)
        offset = params.get("offset", ["0"])[0]
        search = params.get("search", [""])[0]
        order = params.get("order", ["size"])[0]
        size = params.get("size", ["regular"])[0]
        if not offset.isascii() or not offset.isdecimal() or len(offset) > 9:
            self.send_json(400, {"error": "invalidData"})
            return
        try:
            self.send_json(200, self.server.inventory.list(
                search, params.get("pending") == ["1"], int(offset), order, size
            ))
        except RequestError as error:
            self.send_json(400, {"error": str(error)})
        except sqlite3.Error:
            logging.exception("Could not read entity inventory")
            self.send_json(503, {"error": "historyError"})

    def history_result(self, path, query):
        try:
            if path == "/api/history":
                params = parse_qs(query)
                raw = params.get("offset", ["0"])[0]
                entity = params.get("entity", [None])[0]
                if not raw.isascii() or not raw.isdecimal() or len(raw) > 9:
                    self.send_json(400, {"error": "invalidData"})
                    return
                if entity is not None and not ENTITY_ID.fullmatch(entity):
                    self.send_json(400, {"error": "invalidEntities"})
                    return
                self.send_json(200, self.server.history.list(int(raw), entity))
            else:
                entry = self.server.history.get(path.removeprefix("/api/history/"))
                if entry:
                    self.send_json(200, entry)
                else:
                    self.send_json(404, {"error": "historyMissing"})
        except sqlite3.Error:
            logging.exception("Could not read job history")
            self.send_json(503, {"error": "historyError"})

    def job_result(self, job_id):
        with self.server.lock:
            entry = self.server.jobs.get(job_id)
        if not entry:
            self.send_json(404, {"error": "jobExpired"})
            return
        job = entry[1]
        if not job.done():
            self.send_json(202, {"pending": True})
            return
        try:
            result = job.result()
        except JobCancelled:
            self.send_json(409, {"error": "jobCancelled"})
        except RequestError as error:
            self.send_json(400, {"error": str(error)})
        except DatabaseError as error:
            logging.warning("%s", error)
            self.send_json(503, {"error": "databaseError", "detail": str(error)})
        except Exception:
            logging.exception("Operation failed")
            self.send_json(500, {"error": "operationError"})
        else:
            self.send_json(200, result)

    def do_POST(self):
        job_path = self.path.removeprefix("/api/jobs/") if self.path.startswith("/api/jobs/") else ""
        job_id, _, action = job_path.partition("/")
        if action in ("cancel", "pause", "resume"):
            self.control_job(job_id, action)
            return
        if self.path not in ("/api/jobs", "/api/entities/expand", "/api/inventory/refresh", "/api/inventory/mark", "/api/inventory/clear", "/api/history/clear", "/api/schedules"):
            self.send_json(404, {"error": "notFound"})
            return
        if (self.headers.get("X-Recorder-Request") != "1"
                or self.headers.get_content_type() != "application/json"):
            self.send_json(403, {"error": "invalidFormat"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 256 * 1024:
                raise ValueError
            self.connection.settimeout(10)
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, TimeoutError):
            self.send_json(400, {"error": "invalidData"})
            return
        if self.path == "/api/entities/expand":
            try:
                entities = expand_entities(self.server.backend, payload.get("entities"))
            except RequestError as error:
                self.send_json(400, {"error": str(error)})
            except DatabaseError as error:
                logging.warning("%s", error)
                self.send_json(503, {"error": "databaseError", "detail": str(error)})
            else:
                self.send_json(200, {"entities": entities})
            return
        try:
            if self.path == "/api/schedules":
                response = self.server.schedule_action(payload)
            elif self.path == "/api/inventory/refresh":
                response = self.server.refresh_entity(payload.get("entity"))
            elif self.path in ("/api/inventory/clear", "/api/history/clear"):
                if payload.get("confirmed") is not True:
                    raise RequestError("invalidData")
                if self.path == "/api/inventory/clear":
                    with self.server.lock:
                        active = self.server.get_active()
                        if active and active.operation == "inventory":
                            raise RequestError("jobBusy")
                        count = self.server.inventory.clear_measurements()
                else:
                    count = self.server.history.clear()
                self.send_json(200, {"cleared": count})
                return
            elif self.path == "/api/inventory/mark":
                self.server.inventory.set_mark(payload.get("entity"), payload.get("mark"))
                self.send_json(200, {"mark": payload["mark"]})
                return
            else:
                payload.pop("schedule_name", None)
                payload.pop("schedule_id", None)
                payload.pop("schedule_preview", None)
                payload.pop("all_history", None)
                response = {"job": self.server.submit(payload)}
        except RequestError as error:
            self.send_json(409, {"error": str(error)})
        except sqlite3.Error:
            logging.exception("Could not save app data")
            self.send_json(503, {"error": "historyError"})
        else:
            self.send_json(202, response)

    def control_job(self, job_id, action):
        if self.headers.get("X-Recorder-Request") != "1":
            self.send_json(403, {"error": "invalidFormat"})
            return
        job = self.server.get_active()
        accepted = job and job.id == job_id and (
            job.cancel() if action == "cancel" else job.set_paused(action == "pause")
        )
        if not accepted:
            self.send_json(409, {"error": "cannotCancel" if action == "cancel" else "cannotChangePause"})
            return
        self.send_json(202, job.snapshot())

    def do_DELETE(self):
        if not self.path.startswith("/api/history/"):
            self.send_json(404, {"error": "notFound"})
            return
        if self.headers.get("X-Recorder-Request") != "1":
            self.send_json(403, {"error": "invalidFormat"})
            return
        try:
            if self.server.history.delete(self.path.removeprefix("/api/history/")):
                self.send_json(200, {"deleted": True})
            else:
                self.send_json(409, {"error": "historyMissing"})
        except sqlite3.Error:
            logging.exception("Could not delete job history")
            self.send_json(503, {"error": "historyError"})

    def log_request(self, code="-", size="-"):
        # The job URL contains an unguessable identifier.
        if isinstance(code, int) and code >= 500:
            logging.warning("%s returned HTTP %s", self.command, code)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    options = json.loads(Path("/data/options.json").read_text())
    backend = from_options(options, "/homeassistant")
    with Server(("0.0.0.0", 8099), backend, options.get("enable_cleanup") is True,
                "/data/report-history.sqlite3", options=options) as server:
        logging.info("Recorder History is listening on port 8099.")
        server.serve_forever()


if __name__ == "__main__":
    main()
