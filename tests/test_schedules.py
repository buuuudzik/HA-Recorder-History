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
from schedules import Schedules, next_run
from database import RequestError, SQLite
from jobs import History, JobCancelled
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

    def test_queue_order_overlap_and_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app.sqlite3"
            history = History(path)
            store = Schedules(history)
            scope = {"operation": "simplify", "entities": "sensor.test", "keep_days": 1, "delta": "0.1"}
            rule = {"repeat": "daily", "timezone": "Europe/Warsaw", "time": "03:00"}
            entries = {policy: store.save({"name": policy, "scope": {**scope, "entities": f"sensor.{policy}"},
                                          "rule": rule, "overlap": policy})
                       for policy in ("skip", "coalesce", "queue")}
            now = time.time()
            with history.connect() as db:
                db.execute("UPDATE cleanup_schedules SET due = ?", (now - 1,))
            store.collect_due(now, entries["skip"]["id"])
            counts = {item["name"]: item["queued"] for item in store.list()}
            self.assertEqual(counts, {"skip": 0, "coalesce": 1, "queue": 1})
            self.assertIsNone(store.request(entries["coalesce"], None, True))
            self.assertIsNone(store.request(entries["skip"], entries["skip"]["id"], False))
            prioritized = store.request(entries["queue"], entries["queue"]["id"], True)
            self.assertIsNotNone(prioritized)
            store.update_queue(prioritized, "queue_prioritize")
            self.assertEqual(store.queue()[0]["id"], prioritized)
            self.assertTrue(store.queue()[0]["priority"])
            self.assertEqual(store.head()[1], prioritized)

            store = Schedules(History(path))
            self.assertEqual(store.head()[1], prioritized)
            store.update_queue(prioritized, "queue_normal")
            expected = min(entries["coalesce"]["id"], entries["queue"]["id"])
            first = store.head()
            self.assertEqual(first[0]["id"], expected)
            self.assertFalse(first[2])
            store.clear(entries["coalesce"])
            first = store.head()
            self.assertEqual(first[0]["name"], "queue")
            self.assertFalse(first[2])
            store.update_queue(first[1], "queue_remove")
            with self.assertRaisesRegex(RequestError, "scheduleQueueMissing"):
                store.update_queue(first[1], "queue_prioritize")
            self.assertTrue(store.head()[2])
            store.enable(entries["queue"], False)
            self.assertIsNone(store.head())

    def test_full_and_current_year_rules_queue_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Schedules(History(Path(directory) / "app.sqlite3"))
            zone = ZoneInfo("Europe/Warsaw")
            before = datetime(2026, 11, 29, 1, tzinfo=zone).timestamp()
            due = datetime(2026, 11, 29, 3, tzinfo=zone).timestamp()
            rule = {"repeat": "daily", "timezone": zone.key, "time": "03:00"}
            with patch("schedules.time.time", return_value=before):
                store.save({"scope": {"operation": "simplify", "entities": "sensor.test",
                                      "keep_days": 0, "delta": "0.5", "previous_delta": "1"},
                            "rule": rule, "current_rule": rule, "overlap": "skip"})
            store.collect_due(due, None)
            self.assertEqual([item["current_year"] for item in store.queue()], [False, True])

    def test_schedule_is_unique_per_entity(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Schedules(History(Path(directory) / "app.sqlite3"))
            scope = {"operation": "simplify", "entities": "sensor.test", "keep_days": 30, "delta": "0.5"}
            rule = {"repeat": "weekly", "timezone": "Europe/Warsaw", "time": "03:00", "weekday": 2}
            original = store.save({"scope": scope, "rule": rule, "overlap": "queue", "name": "Original"})
            payload = {"duplicate_from": original["id"], "scope": {**scope, "entities": " sensor.test "},
                       "rule": rule, "overlap": "queue"}
            with self.assertRaisesRegex(RequestError, "scheduleEntityTaken"):
                store.save(payload)
            with self.assertRaisesRegex(RequestError, "invalidSchedule"):
                store.save({**payload, "id": original["id"], "confirm_same_entity": True})
            with self.assertRaisesRegex(RequestError, "scheduleEntityTaken"):
                store.save({**payload, "confirm_same_entity": True})
            other = store.save({**payload, "scope": {**scope, "entities": "sensor.other"}})
            self.assertNotEqual(original["id"], other["id"])
            self.assertEqual(other["scope"]["entities"], "sensor.other")
            self.assertEqual(other["rule"], original["rule"])
            self.assertEqual(other["overlap"], original["overlap"])
            self.assertEqual(store.get(original["id"])["name"], "Original")
            self.assertGreater(original["created"], 0)
            updated = store.save({"id": original["id"], "scope": scope, "rule": rule, "name": "Renamed"})
            self.assertEqual(updated["created"], original["created"])

    def test_global_pause_persists_and_holds_schedule_queue(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history_path = root / "app.sqlite3"
            with patch("server.ThreadingHTTPServer.server_bind"), patch("server.ThreadingHTTPServer.server_activate"), \
                    Server(("127.0.0.1", 0), SQLite(root / "states.sqlite3"), True, history_path) as server:
                scope = {"operation": "simplify", "entities": "sensor.test", "keep_days": 1, "delta": "0.1"}
                rule = {"repeat": "daily", "timezone": "Europe/Warsaw", "time": "03:00"}
                schedule = server.schedules.save({"scope": scope, "rule": rule})
                identifier = schedule["id"]
                with server.history.connect() as db:
                    db.execute("UPDATE cleanup_schedules SET due = ?", (time.time() - 30,))
                saved = server.schedules.get(identifier)
                self.assertEqual(server.schedule_action({"action": "pause_all"}), {"paused": True})
                self.assertTrue(Schedules(History(history_path)).paused())

                with patch.object(server, "launch_schedule", return_value="job") as launch:
                    self.assertIsNone(server.dispatch_schedule())
                    self.assertEqual(server.schedules.queue(), [])
                    self.assertEqual(server.schedule_action({"action": "run_current", "id": identifier}),
                                     {"queued": True, "paused": True})
                    self.assertIsNone(server.dispatch_schedule())
                    self.assertTrue(server.schedule_overview()["paused"])
                    self.assertEqual(server.schedules.get(identifier), saved)
                    queue = server.schedules.queue()
                    self.assertEqual(len(queue), 1)
                    self.assertEqual(server.schedules.queued_by_entity(), {"sensor.test": 1})
                    launch.assert_not_called()

                    self.assertEqual(server.schedule_action({"action": "resume_all"}), {"paused": False})
                    self.assertFalse(Schedules(History(history_path)).paused())
                    self.assertEqual(server.dispatch_schedule(), "job")
                    launch.assert_called_once()
                    self.assertEqual(len(server.schedules.queue()), 2)
                    self.assertEqual(server.schedules.get(identifier)["scope"], saved["scope"])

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
                self.assertIsNone(server.schedule_overview()["schedules"][0]["measurement"])
                measure = server.submit({"operation": "inventory", "mode": "single", "entities": "sensor.test"})
                server.jobs[measure][1].result(timeout=5)
                measurement = server.schedule_overview()["schedules"][0]["measurement"]
                self.assertEqual(measurement["entries"], 9)
                self.assertGreater(measurement["stored_bytes"], 0)
                self.assertGreater(measurement["measured"], 0)
                test_schedule = server.schedule_action({"action": "save", "id": identifier, "scope": {**scope, "all_history": True},
                                                        "rule": schedule["rule"]})["schedule"]
                job = server.schedule_action({"action": "test", "id": test_schedule["id"]})["job"]
                tested = server.jobs[job][1].result(timeout=5)
                self.assertEqual(tested["candidates"], 3)
                self.assertNotIn("token", tested)
                self.assertFalse(server.history.get(job)["applying"])
                self.assertEqual(server.schedules.get(test_schedule["id"])["due"], test_schedule["due"])
                self.assertEqual(server.previews.plan[0], preview["token"])
                draft = server.schedule_action({"action": "test_draft", "scope": {**scope, "all_history": True,
                                                "delta": "10"}, "timezone": "Europe/Warsaw"})
                result = server.jobs[draft["job"]][1].result(timeout=5)
                self.assertGreater(result["candidates"], tested["candidates"])
                self.assertNotIn("token", result)
                self.assertEqual(server.schedules.get(identifier)["scope"]["delta"], "0.1")
                self.assertEqual(server.previews.plan[0], preview["token"])
                with server.backend.transaction(write=False) as db:
                    rows, _ = db.execute("SELECT COUNT(*) AS total FROM states")
                self.assertEqual(rows[0]["total"], 10)
                server.schedule_action({"action": "save", "id": identifier, "name": "Temperature",
                                        "scope": scope, "rule": schedule["rule"]})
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
                        self.assertEqual(server.schedule_action({"action": "run", "id": identifier}), {"queued": True})
                        self.assertEqual(server.schedule_action({"action": "run", "id": identifier}), {"skipped": True})
                        self.assertEqual(server.schedules.list()[0]["queued"], 1)
                        server.schedule_action({"action": "clear", "id": identifier})
                        self.assertEqual(server.schedules.list()[0]["queued"], 0)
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

                purge_scope = {"operation": "purge", "entities": "sensor.other", "keep_days": 1}
                purge_schedule = server.schedule_action({"action": "save", "name": "Purge",
                    "scope": purge_scope, "rule": rule})["schedule"]
                with self.assertRaisesRegex(RequestError, "scheduleAllSimplifyOnly"):
                    server.schedule_action({"action": "run_all", "id": purge_schedule["id"]})
                with self.assertRaisesRegex(RequestError, "scheduleAllSimplifyOnly"):
                    server.schedule_action({"action": "save", "name": "Invalid",
                        "scope": {**purge_scope, "all_history": True}, "rule": rule})
                with patch("recorder.queue_purge") as purge:
                    job = server.schedule_action({"action": "test", "id": purge_schedule["id"]})["job"]
                    tested = server.jobs[job][1].result(timeout=5)
                    self.assertNotIn("token", tested)
                    self.assertEqual(tested["candidates"], 0)
                    purge.assert_not_called()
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
