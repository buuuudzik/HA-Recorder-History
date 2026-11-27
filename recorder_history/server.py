"""Serve the dashboard through Supervisor ingress."""

import json
import logging
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from database import DatabaseError, RequestError, from_options
from recorder import run

WEB = Path(__file__).with_name("web")
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
INGRESS_IP = "172.30.32.2"


class Server(ThreadingHTTPServer):
    def __init__(self, address, backend, cleanup, ingress_ip=INGRESS_IP):
        super().__init__(address, Handler)
        self.backend = backend
        self.cleanup = cleanup
        self.ingress_ip = ingress_ip
        self.secret = secrets.token_bytes(32)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.lock = threading.Lock()
        self.active_job = None
        self.jobs = {}

    def verify_request(self, request, client_address):
        return client_address[0] == self.ingress_ip

    def submit(self, payload):
        with self.lock:
            now = time.monotonic()
            self.jobs = {key: (created, job) for key, (created, job) in self.jobs.items()
                         if not job.done() or now - created < 3600}
            if self.active_job and not self.active_job.done():
                raise RequestError("Trwa już operacja. Spróbuj ponownie po jej zakończeniu.")
            if len(self.jobs) >= 32:
                del self.jobs[next(iter(self.jobs))]
            job_id = secrets.token_urlsafe(24)
            self.active_job = self.worker.submit(run, self.backend, payload, self.secret, self.cleanup)
            self.jobs[job_id] = now, self.active_job
            return job_id

    def server_close(self):
        if hasattr(self, "worker"):
            self.worker.shutdown()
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
        path = self.path
        if path in ASSETS:
            filename, mime = ASSETS[path]
            self.send_content(200, mime, (WEB / filename).read_bytes())
        elif path == "/api/config":
            self.send_json(200, {"cleanup": self.server.cleanup})
        elif path.startswith("/api/jobs/"):
            self.job_result(path.removeprefix("/api/jobs/"))
        else:
            self.send_json(404, {"error": "Nie znaleziono strony."})

    def job_result(self, job_id):
        with self.server.lock:
            entry = self.server.jobs.get(job_id)
        if not entry:
            self.send_json(404, {"error": "Wynik wygasł. Uruchom operację ponownie."})
            return
        job = entry[1]
        if not job.done():
            self.send_json(202, {"pending": True})
            return
        try:
            result = job.result()
        except RequestError as error:
            self.send_json(400, {"error": str(error)})
        except DatabaseError as error:
            logging.warning("%s", error)
            self.send_json(503, {"error": f"{error} Sprawdź konfigurację, uprawnienia i dostępność bazy."})
        except Exception:
            logging.exception("Błąd operacji")
            self.send_json(500, {"error": "Błąd operacji. Sprawdź dziennik aplikacji."})
        else:
            self.send_json(200, result)

    def do_POST(self):
        if self.path != "/api/jobs":
            self.send_json(404, {"error": "Nie znaleziono strony."})
            return
        if (self.headers.get("X-Recorder-Request") != "1"
                or self.headers.get_content_type() != "application/json"):
            self.send_json(403, {"error": "Nieprawidłowy format żądania."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError
            self.connection.settimeout(10)
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, TimeoutError):
            self.send_json(400, {"error": "Nieprawidłowe dane żądania."})
            return
        try:
            job_id = self.server.submit(payload)
        except RequestError as error:
            self.send_json(409, {"error": str(error)})
        else:
            self.send_json(202, {"job": job_id})

    def log_request(self, code="-", size="-"):
        # The job URL contains an unguessable identifier.
        if isinstance(code, int) and code >= 500:
            logging.warning("%s returned HTTP %s", self.command, code)


def main():
    options = json.loads(Path("/data/options.json").read_text())
    backend = from_options(options, "/homeassistant")
    with Server(("0.0.0.0", 8099), backend, options.get("enable_cleanup") is True) as server:
        logging.warning("Panel Historia Recorder jest gotowy na porcie 8099.")
        server.serve_forever()


if __name__ == "__main__":
    main()
