"""Track cancellable operations and persist their history separately from Recorder."""

import json
import logging
import math
import sqlite3
import threading
import time
from contextlib import closing, contextmanager


class JobCancelled(Exception):
    pass


class JobControl:
    def __init__(self, job_id, operation, applying, backend):
        self.id = job_id
        self.operation = operation
        self.applying = applying
        self.backend = backend
        self.started = time.time()
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.interrupt = None
        self.cancellable = True
        self.stage = "starting"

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
        with self.lock:
            if not self.cancellable or self.cancelled.is_set():
                return False
            self.cancelled.set()
            logging.info("Job %s: cancellation requested", self.id)
            if self.interrupt:
                try:
                    self.interrupt()
                except Exception as error:
                    logging.warning("Job %s: could not interrupt database session (%s)",
                                    self.id, type(error).__name__)
            return True

    def finish(self):
        with self.lock:
            self.check()
            self.cancellable = False
            self.stage = "finishing"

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
        return {"id": self.id, "operation": self.operation, "applying": self.applying,
                "backend": self.backend, "started": self.started, "stage": self.stage,
                "cancellable": self.cancellable and not self.cancelled.is_set(),
                "cancelling": self.cancelled.is_set()}


class History:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS history (
                    id TEXT PRIMARY KEY, started REAL NOT NULL, finished REAL,
                    operation TEXT NOT NULL, applying INTEGER NOT NULL,
                    backend TEXT NOT NULL, scope TEXT NOT NULL,
                    status TEXT NOT NULL, result TEXT, error TEXT, detail TEXT
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS history_by_time ON history(started DESC, id DESC)")
            db.execute("""
                UPDATE history SET status = 'interrupted', finished = ? WHERE status = 'running'
            """, (time.time(),))

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def start(self, job, payload):
        scope = {key: payload[key] for key in ("entities", "delta", "state")
                 if isinstance(payload.get(key), str)}
        for key in ("start", "end"):
            value = payload.get(key)
            if type(value) in (int, float) and -62135596800 <= value <= 253402300799 and math.isfinite(value):
                scope[key] = value
        with self.connect() as db:
            db.execute("""
                INSERT INTO history (id, started, operation, applying, backend, scope, status)
                VALUES (?, ?, ?, ?, ?, ?, 'running')
            """, (job.id, job.started, job.operation, job.applying, job.backend, json.dumps(scope)))

    def end(self, job_id, status, result=None, error=None, detail=None):
        saved = None if result is None else {key: value for key, value in result.items() if key != "token"}
        with self.connect() as db:
            db.execute("""
                UPDATE history SET finished = ?, status = ?, result = ?, error = ?, detail = ? WHERE id = ?
            """, (time.time(), status, None if saved is None else json.dumps(saved), error, detail, job_id))

    def list(self, offset):
        with self.connect() as db:
            rows = db.execute("""
                SELECT id, started, finished, operation, applying, backend, scope, status
                FROM history ORDER BY started DESC, id DESC LIMIT 51 OFFSET ?
            """, (offset,)).fetchall()
        return {"entries": [self.decode(row) for row in rows[:50]], "more": len(rows) > 50}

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
        if data.get("result") is not None:
            data["result"] = json.loads(data["result"])
        return data
