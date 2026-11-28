"""Calendar scheduling and cleanup through the normal job worker."""

import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from unittest.mock import patch

from server import Server
from schedules import next_run
from database import RequestError, SQLite
from jobs import JobCancelled
from test_recorder import seed


class ScheduleTest(unittest.TestCase):
    def test_calendar_rules(self):
        zone = ZoneInfo("Europe/Warsaw")
        rule = {"timezone": zone.key, "time": "03:00", "repeat": "monthly", "monthday": 31}
        february = datetime(2026, 2, 1, tzinfo=zone).timestamp()
        self.assertEqual(datetime.fromtimestamp(next_run(rule, february), zone),
                         datetime(2026, 3, 31, 3, tzinfo=zone))
        rule.update(repeat="weekly", weekday=0)
        self.assertEqual(datetime.fromtimestamp(next_run(rule, february), zone),
                         datetime(2026, 2, 2, 3, tzinfo=zone))
        rule.update(repeat="once", date="2026-03-29", time="02:30")
        self.assertIsNone(next_run(rule, february))

    def test_schedule_and_direct_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "states.sqlite3"
            with closing(sqlite3.connect(path)) as database, database:
                seed(database.execute)
            with patch("server.ThreadingHTTPServer.server_bind"), patch("server.ThreadingHTTPServer.server_activate"), \
                    Server(("127.0.0.1", 0), SQLite(path), True, root / "app.sqlite3", "127.0.0.1") as server:
                with server.backend.transaction(write=True) as db:
                    db.execute("UPDATE states SET last_updated_ts = last_updated_ts + ?", (time.time() - 120,))
                scope = {"operation": "simplify", "entities": "sensor.test", "keep_days": 1,
                         "delta": "0.1", "extra_state": "unavailable"}
                job = server.submit({**scope, "sample_size": 4})
                preview = server.jobs[job][1].result(timeout=5)
                self.assertEqual(len(preview["sample"]), 4)
                self.assertEqual(preview["unusual_states"], {"unavailable": 3, "Unavailable": 1})
                self.assertEqual(preview["candidates"], 3)

                saved = server.schedule_action({"action": "save", "name": "Temperature",
                    "scope": scope, "rule": {"repeat": "daily", "timezone": "Europe/Warsaw", "time": "03:00"}})
                schedule = saved["schedule"]
                identifier = schedule["id"]
                server.schedule_action({"action": "pause", "id": identifier})
                self.assertFalse(server.schedules.get(identifier)["enabled"])
                server.schedule_action({"action": "resume", "id": identifier})
                self.assertTrue(server.schedules.get(identifier)["enabled"])
                job = server.schedule_action({"action": "run", "id": identifier})["job"]
                self.assertEqual(server.jobs[job][1].result(timeout=5)["deleted"], 0)
                self.assertIn("end", server.history.get(job)["scope"])
                job = server.schedule_action({"action": "run_all", "id": identifier})["job"]
                self.assertEqual(server.jobs[job][1].result(timeout=5)["deleted"], 3)
                self.assertNotIn("end", server.history.get(job)["scope"])
                self.assertTrue(server.history.get(job)["scope"]["all_history"])
                self.assertEqual(server.schedules.get(identifier)["scope"]["keep_days"], 1)
                self.assertEqual(server.history.get(job)["scope"]["schedule_name"], "Temperature")
                with server.history.connect() as db:
                    db.execute("UPDATE cleanup_schedules SET due = ? WHERE id = ?", (time.time() - 1, identifier))
                job = server.dispatch_schedule()
                self.assertIsNotNone(job)
                server.jobs[job][1].result(timeout=5)
                self.assertGreater(server.schedules.get(identifier)["due"], time.time())
                self.assertIsNone(server.dispatch_schedule())
                self.assertIn(identifier, [item["id"] for item in server.schedules.list()])

                started = threading.Event()
                release = threading.Event()

                def hold_scan(db, operation, data, conditions, params, entities, backend, candidates, control):
                    started.set()
                    release.wait(5)
                    control.check()

                with patch("recorder.scan", hold_scan):
                    job = server.schedule_action({"action": "run", "id": identifier})["job"]
                    try:
                        self.assertTrue(started.wait(5))
                        server.schedule_action({"action": "cancel", "id": identifier})
                    finally:
                        release.set()
                    with self.assertRaises(JobCancelled):
                        server.jobs[job][1].result(timeout=5)
                self.assertEqual(server.history.get(job)["status"], "cancelled")
                with patch("recorder.queue_purge") as purge:
                    job = server.submit({"operation": "purge", "entities": "sensor.test", "keep_days": 10, "direct": True})
                    self.assertEqual(server.jobs[job][1].result(timeout=5)["queued"], True)
                    purge.assert_called_once_with("sensor.test", 10)

                rule = schedule["rule"]
                server.schedule_action({"action": "save", "id": identifier, "name": "Temperature",
                                        "scope": {**scope, "all_history": True}, "rule": rule})
                job = server.schedule_action({"action": "run", "id": identifier})["job"]
                server.jobs[job][1].result(timeout=5)
                self.assertTrue(server.history.get(job)["scope"]["all_history"])

                purge_scope = {"operation": "purge", "entities": "sensor.test", "keep_days": 1}
                purge_schedule = server.schedule_action({"action": "save", "name": "Purge",
                    "scope": purge_scope, "rule": rule})["schedule"]
                with self.assertRaisesRegex(RequestError, "scheduleAllSimplifyOnly"):
                    server.schedule_action({"action": "run_all", "id": purge_schedule["id"]})
                with self.assertRaisesRegex(RequestError, "scheduleAllSimplifyOnly"):
                    server.schedule_action({"action": "save", "name": "Invalid",
                        "scope": {**purge_scope, "all_history": True}, "rule": rule})
                server.schedule_action({"action": "delete", "id": purge_schedule["id"]})
                server.schedule_action({"action": "delete", "id": identifier})
                self.assertEqual(server.schedules.list(), [])
                unnamed = server.schedule_action({"action": "save", "name": "  ", "scope": scope,
                                                  "rule": rule})["schedule"]
                self.assertEqual(unnamed["name"], "")
                job = server.schedule_action({"action": "run", "id": unnamed["id"]})["job"]
                server.jobs[job][1].result(timeout=5)
                saved_scope = server.history.get(job)["scope"]
                self.assertEqual(saved_scope["schedule_name"], "")
                self.assertEqual(saved_scope["entities"], "sensor.test")
                self.assertEqual(saved_scope["keep_days"], 1)
