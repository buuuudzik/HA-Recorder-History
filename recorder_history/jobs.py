"""Track cancellable operations and persist their history separately from Recorder."""

import json
import logging
import math
import sqlite3
import threading
import time
from collections import OrderedDict
from contextlib import closing, contextmanager

from recorder import ENTITY_ID, split_entity_ids


class JobCancelled(Exception):
    pass


class JobControl:
    def __init__(self, job_id, operation, applying, backend, pausable=False, scannable=False):
        self.id = job_id
        self.operation = operation
        self.applying = applying
        self.backend = backend
        self.started = time.time()
        self.started_monotonic = time.monotonic()
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.condition = threading.Condition(self.lock)
        self.pausable = pausable
        self.pause_state = "running"
        self.interrupt = None
        self.cancellable = True
        self.stage = "starting"
        self.progress = None
        self.analysis_progress = None
        self.analysis_sample = None
        self.cleanup_progress = None
        self.maintenance_progress = None
        self.current_year = False
        self.schedule_id = None
        self.schedule_name = None
        self.schedule_scope = None
        self.scannable = scannable or pausable
        self.scan_started = False
        self.pending_entities = OrderedDict()
        self.current_entity = None
        self.current_baseline = False
        self.measurement = None
        self.entities_done = 0
        self.next_entity = None

    def check(self):
        if self.cancelled.is_set():
            raise JobCancelled

    @contextmanager
    def connection(self, interrupt):
        with self.lock:
            self.check()
            self.interrupt = interrupt
        try:
            yield
        finally:
            with self.lock:
                self.interrupt = None

    def cancel(self):
        with self.condition:
            if not self.cancellable or self.cancelled.is_set():
                return False
            self.cancelled.set()
            self.condition.notify_all()
            logging.info("Job %s: cancellation requested", self.id)
            if self.interrupt:
                try:
                    self.interrupt()
                except Exception as error:
                    logging.warning("Job %s: could not interrupt database session (%s)",
                                    self.id, type(error).__name__)
            return True

    def set_paused(self, paused):
        with self.condition:
            if not self.pausable or not self.cancellable or self.cancelled.is_set():
                return False
            if paused and self.pause_state == "running":
                self.pause_state = "requested"
                logging.info("Job %s: pause requested", self.id)
            elif not paused and self.pause_state != "running":
                self.pause_state = "running"
                self.condition.notify_all()
                logging.info("Job %s: resumed", self.id)
            return True

    def _update_progress(self):
        self.next_entity = next(iter(self.pending_entities), None)
        if self.scan_started:
            total = self.entities_done + len(self.pending_entities) + (self.current_entity is not None)
            self.progress = (self.entities_done, total, self.current_entity) if total else None

    def prioritize_entity(self, entity, baseline=False):
        with self.condition:
            if not self.scannable or not self.cancellable or self.cancelled.is_set():
                return False
            if entity != self.current_entity or (baseline and not self.current_baseline):
                self.pending_entities[entity] = baseline or self.pending_entities.get(entity, False)
                self.pending_entities.move_to_end(entity, last=False)
                self._update_progress()
            return True

    def prepare_scan(self, entities, baseline=False):
        with self.condition:
            self.check()
            self.scan_started = True
            for entity in entities:
                self.pending_entities[entity] = baseline or self.pending_entities.get(entity, False)
            self._update_progress()

    def take_entity(self):
        with self.condition:
            self.check()
            while self.pending_entities and self.pause_state != "running":
                if self.pause_state == "requested":
                    self.pause_state = "paused"
                    logging.info("Job %s: paused before the next entity (%s done)", self.id, self.entities_done)
                self.condition.wait()
                self.check()
            if not self.pending_entities:
                self._finish()
                return None
            self.current_entity, self.current_baseline = self.pending_entities.popitem(last=False)
            self._update_progress()
            return self.current_entity

    def complete_entity(self):
        with self.condition:
            self.entities_done += 1
            self.current_entity = None
            self.current_baseline = False
            self.measurement = None
            self._update_progress()

    def update_measurement(self, stage, batch=0, entries=0, stored_bytes=0, attempt=None):
        with self.lock:
            self.measurement = {
                "stage": stage, "batch": batch, "entries": entries, "stored_bytes": stored_bytes,
                "attempt": attempt if attempt is not None else (self.measurement or {}).get("attempt", 1),
                "started": time.time(),
            }

    def _finish(self):
        self.cancellable = False
        self.pause_state = "running"
        self.stage = "finishing"

    def finish(self):
        with self.lock:
            self.check()
            self._finish()

    @contextmanager
    def phase(self, stage):
        self.check()
        self.stage = stage
        started = time.monotonic()
        logging.info("Job %s: %s started; waiting for completion", self.id, stage)
        try:
            yield
        finally:
            logging.info("Job %s: %s ended after %.2fs", self.id, stage, time.monotonic() - started)
        self.check()

    def snapshot(self):
        progress = self.progress
        return {"id": self.id, "operation": self.operation, "applying": self.applying,
                "backend": self.backend, "started": self.started, "stage": self.stage,
                "cancellable": self.cancellable and not self.cancelled.is_set(),
                "cancelling": self.cancelled.is_set(),
                "accepts_entities": self.scannable and self.cancellable and not self.cancelled.is_set(),
                "next_entity": self.next_entity,
                "measurement": self.measurement,
                "analysis_progress": self.analysis_progress,
                "analysis_sample": self.analysis_sample,
                "cleanup_progress": self.cleanup_progress,
                "maintenance_progress": self.maintenance_progress,
                "schedule_id": self.schedule_id,
                "schedule_name": self.schedule_name,
                "schedule_scope": self.schedule_scope,
                "pausable": self.pausable and self.cancellable and not self.cancelled.is_set(),
                "pause_state": self.pause_state,
                "progress": dict(zip(("done", "total", "entity"), progress)) if progress else None}


class History:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS history (
                    id TEXT PRIMARY KEY, started REAL NOT NULL, finished REAL,
                    operation TEXT NOT NULL, applying INTEGER NOT NULL,
                    backend TEXT NOT NULL, scope TEXT NOT NULL,
                    status TEXT NOT NULL, result TEXT, error TEXT, detail TEXT
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS history_by_time ON history(started DESC, id DESC)")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version < 1:
                db.execute("""
                    CREATE TABLE history_entities (
                        entity TEXT NOT NULL,
                        history_id TEXT NOT NULL REFERENCES history(id) ON DELETE CASCADE,
                        PRIMARY KEY (entity, history_id)
                    ) WITHOUT ROWID
                """)
                db.execute("CREATE INDEX history_entities_by_job ON history_entities(history_id)")
                for row in db.execute("SELECT id, scope, result FROM history"):
                    scope = json.loads(row["scope"])
                    self.index_entities(db, row["id"], split_entity_ids(scope.get("entities", "")))
                    if row["result"] is not None:
                        self.index_result(db, row["id"], json.loads(row["result"]))
            if version < 2:
                columns = {row["name"] for row in db.execute("PRAGMA table_info(history)")}
                if "stale" not in columns:
                    db.execute("ALTER TABLE history ADD COLUMN stale INTEGER NOT NULL DEFAULT 0")
                db.execute("PRAGMA user_version = 2")
            db.execute("""
                UPDATE history SET status = 'interrupted', finished = ? WHERE status = 'running'
            """, (time.time(),))

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    @staticmethod
    def index_entities(db, job_id, entities):
        db.executemany("INSERT OR IGNORE INTO history_entities VALUES (?, ?)",
                       ((entity, job_id) for entity in entities if ENTITY_ID.fullmatch(entity)))

    def index_result(self, db, job_id, saved):
        self.index_entities(db, job_id, (item["entity"] for item in saved.get("entities", [])))

    def start(self, job, payload, queue_id=None):
        scope = {key: payload[key] for key in ("entities", "delta", "previous_delta", "state", "extra_state", "protected_values", "schedule_name")
                 if isinstance(payload.get(key), str)}
        for key in ("states", "extra_states"):
            values = payload.get(key)
            if isinstance(values, list) and len(values) <= 50 and all(
                isinstance(value, str) and 1 <= len(value) <= 255 for value in values
            ):
                scope[key] = values
        if job.schedule_id and job.current_year:
            scope["current_year"] = True
        if job.schedule_id and payload.get("all_history") is True:
            scope["all_history"] = True
        if job.operation == "inventory" and isinstance(payload.get("mode"), str):
            scope["mode"] = payload["mode"]
        if job.operation == "repack":
            if payload.get("sequence") is True:
                scope["sequence"] = True
            if payload.get("override_space_check") is True:
                scope["override_space_check"] = True
            table = payload.get("table")
            if isinstance(table, str) and 1 <= len(table) <= 64:
                scope["table"] = table
        days = payload.get("keep_days")
        if type(days) is int and 0 <= days <= 365000:
            scope["keep_days"] = days
        for key in ("start", "end", "year_start", "year_end"):
            value = payload.get(key)
            if type(value) in (int, float) and -62135596800 <= value <= 253402300799 and math.isfinite(value):
                scope[key] = value
        with self.connect() as db:
            db.execute("""
                INSERT INTO history (id, started, operation, applying, backend, scope, status)
                VALUES (?, ?, ?, ?, ?, ?, 'running')
            """, (job.id, job.started, job.operation, job.applying, job.backend, json.dumps(scope)))
            self.index_entities(db, job.id, split_entity_ids(scope.get("entities", "")))
            if queue_id is not None:
                db.execute("DELETE FROM cleanup_queue WHERE id = ?", (queue_id,))

    def end(self, job_id, status, result=None, error=None, detail=None):
        saved = None if result is None else {key: value for key, value in result.items() if key != "token"}
        finished = time.time()
        with self.connect() as db:
            db.execute("""
                UPDATE history SET finished = ?, status = ?, result = ?, error = ?, detail = ? WHERE id = ?
            """, (finished, status, None if saved is None else json.dumps(saved), error, detail, job_id))
            if saved is not None:
                self.index_result(db, job_id, saved)
                self.mark_affected(db, job_id, saved)

    @staticmethod
    def bounds(entry):
        scope = json.loads(entry["scope"])
        if entry["operation"] in ("purge", "repack") and "keep_days" in scope:
            anchor = entry["finished"] if entry["applying"] else entry["started"]
            return None, anchor - scope["keep_days"] * 86400
        start, end = scope.get("start"), scope.get("end")
        if scope.get("current_year") and "year_start" in scope and "year_end" in scope:
            start = max(start if start is not None else scope["year_start"], scope["year_start"])
            end = min(end if end is not None else scope["year_end"], scope["year_end"])
        return start, end

    def mark_affected(self, db, job_id, saved):
        if not (saved.get("deleted", 0) > 0 or saved.get("queued") or saved.get("commit_unknown")):
            return
        job = db.execute("SELECT * FROM history WHERE id = ?", (job_id,)).fetchone()
        global_purge = job["operation"] == "repack"
        if global_purge and json.loads(job["scope"]).get("keep_days", 365000) >= 365000:
            return
        start, end = self.bounds(job)
        if start is not None and end is not None and start >= end:
            return
        earlier = db.execute("""
            SELECT h.id, h.started, h.finished, h.operation, h.applying, h.scope
            FROM history h
            WHERE h.id != ? AND h.backend = ? AND h.finished <= ?
              AND h.status IN ('completed', 'queued') AND h.stale = 0
              AND (? OR EXISTS (
                  SELECT 1 FROM history_entities affected
                  JOIN history_entities previous ON previous.entity = affected.entity
                  WHERE affected.history_id = ? AND previous.history_id = h.id
              ))
        """, (job_id, job["backend"], job["started"], global_purge, job_id)).fetchall()
        stale = []
        for entry in earlier:
            previous_start, previous_end = self.bounds(entry)
            if ((end is None or previous_start is None or previous_start < end)
                    and (previous_end is None or start is None or start < previous_end)):
                stale.append((entry["id"],))
        db.executemany("UPDATE history SET stale = 1 WHERE id = ?", stale)

    def list(self, offset, entity=None):
        with self.connect() as db:
            entity_join = ("JOIN history_entities e ON e.history_id = h.id AND e.entity = ?"
                           if entity is not None else "")
            params = (entity, offset) if entity is not None else (offset,)
            rows = db.execute(f"""
                SELECT h.id, h.started, h.finished, h.operation, h.applying, h.backend, h.scope, h.status, h.stale
                FROM history h {entity_join} ORDER BY h.started DESC, h.id DESC LIMIT 51 OFFSET ?
            """, params).fetchall()
        return {"entries": [self.decode(row) for row in rows[:50]], "more": len(rows) > 50}

    def recovery_candidates(self, backend):
        with self.connect() as db:
            rows = db.execute("""
                SELECT result, scope, finished FROM history
                WHERE backend = ? AND operation = 'simplify' AND applying = 0
                  AND status = 'completed' AND stale = 0 AND result IS NOT NULL
                ORDER BY finished DESC, id DESC LIMIT 100
            """, (backend,)).fetchall()
        latest = {}
        for row in rows:
            scope = json.loads(row["scope"])
            for entity in json.loads(row["result"]).get("entities", []):
                identifier = entity.get("entity")
                if identifier and identifier not in latest:
                    latest[identifier] = {**entity, "measured": row["finished"],
                                          "start": scope.get("start"), "end": scope.get("end")}
        return sorted((item for item in latest.values() if item["bytes"] > 0),
                      key=lambda item: (-item["bytes"], item["entity"]))[:8]

    def get(self, job_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM history WHERE id = ?", (job_id,)).fetchone()
        return self.decode(row) if row else None

    def delete(self, job_id):
        with self.connect() as db:
            return db.execute("DELETE FROM history WHERE id = ? AND status != 'running'", (job_id,)).rowcount > 0

    @staticmethod
    def decode(row):
        data = dict(row)
        data["scope"] = json.loads(data["scope"])
        finished = data["finished"]
        data["duration"] = (max(0, finished - data["started"])
                            if finished is not None and data["status"] in ("completed", "queued", "partial") else None)
        if data.get("result") is not None:
            data["result"] = json.loads(data["result"])
        return data
