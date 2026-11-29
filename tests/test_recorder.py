"""Exercise byte accounting and cleanup against both Recorder backends."""

import json
import os
import sqlite3
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from database import DatabaseConnectionLost, MariaDB, RequestError, SQLite
from ha_recorder import queue_purge, queue_repack
from inventory import Inventory
from jobs import History, JobCancelled, JobControl
from maintenance import RESERVE_BYTES, Repack, sensor_free_bytes
from recorder import CleanupPreviews, delete_candidates, entity_extrema, expand_entities, measure_entity, report, run

DDL = (
    "CREATE TABLE states_meta (metadata_id INTEGER PRIMARY KEY, entity_id VARCHAR(255) NOT NULL UNIQUE)",
    "CREATE TABLE state_attributes (attributes_id INTEGER PRIMARY KEY, shared_attrs TEXT)",
    """CREATE TABLE states (
        state_id INTEGER PRIMARY KEY,
        metadata_id INTEGER REFERENCES states_meta (metadata_id),
        state VARCHAR(255),
        old_state_id INTEGER,
        attributes_id INTEGER REFERENCES state_attributes (attributes_id),
        last_updated_ts DOUBLE,
        attributes TEXT,
        context_id_bin VARBINARY(16),
        context_user_id_bin VARBINARY(16),
        context_parent_id_bin VARBINARY(16),
        FOREIGN KEY (old_state_id) REFERENCES states (state_id)
    )""",
    "CREATE INDEX states_time ON states (metadata_id, last_updated_ts)",
    "CREATE INDEX states_old ON states (old_state_id)",
)


def seed(execute, suffix=""):
    for statement in DDL[:3]:
        execute(statement + suffix)
    for statement in DDL[3:]:
        execute(statement)
    execute("INSERT INTO states_meta VALUES (1, 'sensor.test'), (2, 'sensor.other')")
    execute("INSERT INTO state_attributes VALUES (1, ?), (2, ?)", ('{"unit":"°C"}', '{"unit":"°F"}'))
    history = [
        ("10", 1), ("10.1", 1), ("10.2", 1), ("10.2", 2), ("unavailable", 2),
        ("unavailable", 2), ("Unavailable", 2), ("12", 2), ("unavailable", 2),
    ]
    for state_id, (state, attributes) in enumerate(history, start=1):
        execute("INSERT INTO states VALUES (?, 1, ?, ?, ?, ?, NULL, NULL, NULL, NULL)",
                (state_id, state, state_id - 1 or None, attributes, state_id))
    execute("INSERT INTO states VALUES (10, 2, 'on', NULL, 1, 2, NULL, NULL, NULL, NULL)")


class RecorderTest(unittest.TestCase):
    def verify_backend(self, backend):
        previews = CleanupPreviews()
        self.addCleanup(previews.close)

        def query(operation, cleanup=True, control=None, **params):
            return run(backend, {"operation": operation, **params}, b"test-key", cleanup, control=control, previews=previews)

        report = query("report")
        self.assertEqual(report["entries"], 10)
        self.assertEqual(report["shared_bytes"], 28)
        self.assertEqual(report["shared_reference_bytes"], 140)
        self.assertEqual(report["logical_bytes"], 522)
        self.assertEqual(entity_extrema(backend, "sensor.test", 2, 8), {"min": "10.1", "max": "10.2"})
        self.assertEqual(entity_extrema(backend, "sensor.test", 5, 8), {"min": None, "max": None})
        with self.assertRaisesRegex(RequestError, "invalidRange"):
            entity_extrema(backend, "sensor.test", 0, 2 * 86400)
        filtered = query("report", entities="sensor.test,sensor.none", start=2, end=3)
        self.assertEqual([row["entries"] for row in filtered["entities"]], [1, 0])

        simplify = {"entities": "sensor.test", "delta": "0.1"}
        preview = query("simplify", **simplify)
        self.assertEqual([row["ts"] for row in preview["sample"]], list(range(1, 10)))
        self.assertEqual([row["ts"] for row in preview["sample"] if row["candidate"]], [2, 6])
        with self.assertRaises(RequestError):
            query("simplify", cleanup=False, token=preview["token"], **simplify)
        if backend.name == "MariaDB":
            def change_anchor_after_scan(db, candidates, control, engine):
                with backend.transaction(write=True) as other:
                    other.execute("UPDATE states SET state='changed' WHERE state_id=1")
                return delete_candidates(db, candidates, control, engine)

            with patch("recorder.delete_candidates", change_anchor_after_scan), self.assertRaisesRegex(
                RequestError, "stalePreview"
            ):
                query("simplify", token=preview["token"], **simplify)
            self.assertEqual(query("report")["entries"], 10)
            with backend.transaction(write=True) as db:
                db.execute("UPDATE states SET state='10' WHERE state_id=1")
            preview = query("simplify", **simplify)
        with backend.transaction(write=True) as db:
            db.execute("UPDATE states SET state='11' WHERE state_id=2")
        with self.assertRaises(RequestError):
            query("simplify", token=preview["token"], **simplify)
        self.assertEqual(query("report")["entries"], 10)
        preview = query("simplify", **simplify)
        self.assertEqual(query("simplify", token=preview["token"], **simplify), {"deleted": 1})

        multi = {"entities": "sensor.test", "states": ["unavailable", "Unavailable"]}
        preview = query("remove", **multi)
        self.assertEqual([row["ts"] for row in preview["sample"] if row["candidate"]], [5, 7])
        with self.assertRaisesRegex(RequestError, "cleanupPreviewExpired"):
            query("remove", **{**multi, "states": ["unavailable"]}, token=preview["token"])
        preview = query("simplify", **simplify, extra_states=["unavailable", "Unavailable"])
        self.assertEqual([row["ts"] for row in preview["sample"] if row["reason"] == "state"], [5, 7])

        remove = {"entities": "sensor.test", "state": "unavailable"}
        preview = query("remove", **remove)
        self.assertEqual([row["ts"] for row in preview["sample"] if row["candidate"]], [5])
        self.assertEqual(query("remove", token=preview["token"], **remove), {"deleted": 1})
        with backend.transaction(write=False) as db:
            rows, _ = db.execute("SELECT state_id, state, old_state_id FROM states ORDER BY state_id")
            self.assertEqual([row["state_id"] for row in rows], [1, 2, 3, 4, 7, 8, 9, 10])
            self.assertEqual(rows[4]["state"], "Unavailable")
            self.assertIsNone(rows[4]["old_state_id"])
            self.assertEqual(rows[6]["state"], "unavailable")

        with backend.transaction(write=True) as db:
            db.execute("INSERT INTO states_meta VALUES (100, 'sensor.bulk')")
            for offset in range(1, 331):
                db.execute("""
                    INSERT INTO states (state_id, metadata_id, state, old_state_id, last_updated_ts)
                    VALUES (?, 100, ?, ?, ?)
                """, (1000 + offset, "keep" if offset <= 120 else "remove",
                      999 + offset if offset > 1 else None, offset))
        bulk = {"entities": "sensor.bulk", "state": "remove"}
        preview = query("remove", **bulk)
        self.assertEqual(preview["candidates"], 208)
        self.assertEqual([row["ts"] for row in preview["sample"]], list(range(96, 196)))
        self.assertEqual([row["ts"] for row in preview["sample"] if row["candidate"]], list(range(121, 196)))
        with backend.transaction(write=True) as db:
            db.execute("""
                INSERT INTO states (state_id, metadata_id, state, last_updated_ts)
                VALUES (1331, 100, 'remove', 331)
            """)
        if backend.name == "MariaDB":
            attempts = 0

            def fail_second_batch(db, candidates, control, engine):
                nonlocal attempts
                attempts += 1
                if attempts == 2:
                    raise RequestError("stalePreview")
                return delete_candidates(db, candidates, control, engine)

            with patch("recorder.DELETE_TRANSACTION_SIZE", 100), patch(
                "recorder.delete_candidates", fail_second_batch
            ), patch("recorder.scan", side_effect=AssertionError("unexpected second scan")):
                control = JobControl("bulk-test", "remove", True, backend.name)
                partial = query("remove", token=preview["token"], control=control, **bulk)
            self.assertEqual(control.snapshot()["cleanup_progress"], {"deleted": 100, "total": 208, "batch": 0})
            self.assertEqual((partial["deleted"], partial["total"], partial["cleanup_error"]),
                             (100, 208, "stalePreview"))
            self.assertEqual(query("report", entities="sensor.bulk")["entries"], 231)
            preview = query("remove", **bulk)
        with patch("recorder.scan", side_effect=AssertionError("unexpected second scan")):
            self.assertEqual(query("remove", token=preview["token"], **bulk),
                             {"deleted": preview["candidates"]})
        with self.assertRaisesRegex(RequestError, "cleanupPreviewExpired"):
            query("remove", token=preview["token"], **bulk)
        with backend.transaction(write=False) as db:
            rows, _ = db.execute("SELECT state_id FROM states WHERE state_id = 1331")
            self.assertEqual(len(rows), 1)


    def test_dedupe_protects_values_except_adjacent_repeats(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "states.db"
            with closing(sqlite3.connect(path)) as db, db:
                seed(db.execute)
                db.execute("INSERT INTO states_meta VALUES (1000, 'sensor.protected')")
                values = ["5.4", "6.7", "0", "0.0", "3", "0", "100.00", "100", "100.0", "9", "8"]
                db.executemany("""
                    INSERT INTO states (state_id, metadata_id, state, last_updated_ts, attributes_id)
                    VALUES (?, 1000, ?, ?, ?)
                """, ((100 + index, state, index, 2 if index == 8 else 1)
                      for index, state in enumerate(values)))
            backend = SQLite(path)
            options = {"operation": "simplify", "entities": "sensor.protected", "delta": "200"}
            result = run(backend, options, b"test-key", False)
            self.assertEqual([row["ts"] for row in result["sample"] if not row["candidate"]][:3], [0, 2, 5])
            result = run(backend, {**options, "protected_values": "0, 100", "extra_state": "0"},
                         b"test-key", False)
            self.assertEqual([row["ts"] for row in result["sample"] if not row["candidate"]],
                             [0, 2, 5, 6, 8, 9, 10])
            result = run(backend, {**options, "protected_values": ""}, b"test-key", False)
            self.assertTrue(result["sample"][2]["candidate"])
            previews = CleanupPreviews()
            self.addCleanup(previews.close)
            options = {**options, "protected_values": "0, 100"}
            result = run(backend, options, b"test-key", True, previews=previews)
            after = run(backend, {**options, "token": result["token"]}, b"test-key", True, previews=previews)
            self.assertEqual(after["deleted"], 4)
            with backend.transaction(write=False) as db:
                rows, _ = db.execute("SELECT state FROM states WHERE metadata_id = 1000 ORDER BY state_id")
            self.assertEqual([row["state"] for row in rows], ["5.4", "0", "0", "100.00", "100.0", "9", "8"])

    def test_yearly_deltas_preserve_boundary_and_use_separate_thresholds(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "states.db"
            with closing(sqlite3.connect(path)) as db, db:
                seed(db.execute)
                db.execute("INSERT INTO states_meta VALUES (1000, 'sensor.yearly')")
                values = [(10, "20"), (11, "20.7"), (12, "21.6"), (20, "21.7"),
                          (21, "22.4"), (22, "22.6"), (23, "23.6"), (24, "23.7")]
                db.executemany("""
                    INSERT INTO states (state_id, metadata_id, state, last_updated_ts)
                    VALUES (?, 1000, ?, ?)
                """, ((100 + i, state, ts) for i, (ts, state) in enumerate(values)))
            result = run(SQLite(path), {"operation": "simplify", "entities": "sensor.yearly",
                                       "delta": "0.5", "previous_delta": "1", "year_start": 20},
                         b"test-key", False)
            self.assertEqual([row["ts"] for row in result["sample"] if row["candidate"]], [11, 22])

    def verify_repack(self, backend):
        options = {"repack_data_free_sensor": "sensor.data", "repack_temp_free_sensor": "sensor.temp"}
        job = JobControl("repack", "repack", True, backend.name)
        repack = Repack(backend, True, options)
        if isinstance(backend, MariaDB):
            # The default test account has privileges on its schema but lacks PROCESS.
            self.assertIsNone(repack.reclaimable_space())
        else:
            with backend.transaction(write=True) as db:
                db.execute("CREATE TABLE free_space_probe AS SELECT zeroblob(1048576) AS data")
                db.execute("DROP TABLE free_space_probe")
            self.assertGreaterEqual(repack.reclaimable_space(), 1048576)
        payload = {"confirmed": True, "keep_days": 30}
        with patch("maintenance.shutil.disk_usage", return_value=SimpleNamespace(free=10**10)) as disk, \
                patch("maintenance.sensor_free_bytes", return_value=10**10) as sensor, \
                patch("maintenance.queue_repack") as queue:
            if isinstance(backend, MariaDB):
                self.assertEqual(Repack(backend, True, {}).space()["reason"], "repackSensorsRequired")
            ready = repack.space()
            self.assertTrue(ready["ready"])
            self.assertGreater(ready["allocated"], 0)
            if isinstance(backend, MariaDB):
                self.assertIn("states", {table["name"] for table in ready["tables"]})
            self.assertEqual(ready["required"], 2 * ready["allocated"] + RESERVE_BYTES)

            disk.return_value = SimpleNamespace(free=0)
            sensor.side_effect = lambda entity, now: 0 if entity == "sensor.temp" else 10**10
            with self.assertRaisesRegex(RequestError, "repackLowSpace"):
                repack.run(payload, job)
            queue.assert_not_called()
            override = {**payload, "override_space_check": True}
            with self.assertRaisesRegex(RequestError, "repackConfirmationRequired"):
                repack.run({**override, "confirmed": False}, job)
            with self.assertRaisesRegex(RequestError, "cleanupForbidden"):
                Repack(backend, False, options).run(override, job)
            override_job = JobControl("override", "repack", True, backend.name)
            with self.assertLogs(level="WARNING"):
                self.assertTrue(repack.run(override, override_job)["queued"])
            queue.assert_called_once_with(30)
            queue.reset_mock()

            disk.return_value = SimpleNamespace(free=10**10)
            sensor.side_effect = None
            with self.assertRaisesRegex(RequestError, "repackConfirmationRequired"):
                repack.run({**payload, "confirmed": False}, job)
            with self.assertRaisesRegex(RequestError, "cleanupForbidden"):
                Repack(backend, False, options).run(payload, job)
            with self.assertRaisesRegex(RequestError, "invalidRepackDays"):
                repack.run({**payload, "keep_days": 0}, job)
            self.assertEqual(repack.run(payload, job), {"queued": True, "repack": True})
            queue.assert_called_once_with(30)
            table_job = JobControl("table", "repack", True, backend.name)
            if isinstance(backend, MariaDB):
                table_check = repack.space(table="states")
                self.assertGreater(table_check["allocated"], 0)
                self.assertLessEqual(table_check["allocated"], ready["allocated"])
                self.assertEqual(repack.run({"table": "states", "confirmed": True}, table_job),
                                 {"repack": True, "optimized_table": "states"})
                self.assertEqual(run(backend, {"operation": "report"}, b"test-key", False)["entries"], 10)
                sequence_job = JobControl("sequence", "repack", True, backend.name)
                self.assertEqual(repack.run({"sequence": True, "confirmed": True}, sequence_job)["optimized_tables"],
                                 ["state_attributes", "states"])
            with self.assertRaisesRegex(RequestError, "repackTableUnavailable"):
                repack.run({"table": "missing", "confirmed": True, "override_space_check": True},
                           JobControl("missing", "repack", True, backend.name))
            queue.assert_called_once_with(30)

    def test_repack_sensor_units_and_age(self):
        reading = {"state": "2.5", "last_reported": "2026-11-27T10:00:00+00:00",
                   "attributes": {"unit_of_measurement": "GiB"}}
        now = 1795773600
        with patch("maintenance.read_entity_state", return_value=reading):
            self.assertEqual(sensor_free_bytes("sensor.disk", now), int(2.5 * 1024**3))
            with self.assertRaisesRegex(RequestError, "repackSensorInvalid"):
                sensor_free_bytes("sensor.disk", now + 301)
            reading["state"] = "unavailable"
            with self.assertRaisesRegex(RequestError, "repackSensorInvalid"):
                sensor_free_bytes("sensor.disk", now)

    def test_repack_sends_native_action_with_retention(self):
        with patch.dict(os.environ, {"SUPERVISOR_TOKEN": "test-token"}):
            with patch("ha_recorder.urlopen") as request:
                queue_repack(365000)
        sent = request.call_args.args[0]
        self.assertTrue(sent.full_url.endswith("/api/services/recorder/purge"))
        self.assertEqual(json.loads(sent.data), {"repack": True, "apply_filter": False, "keep_days": 365000})

    def test_inventory_retries_interrupted_measurement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "recorder.db"
            with sqlite3.connect(path) as db:
                seed(db.execute)
            backend = SQLite(path)
            inventory = Inventory(History(root / "inventory.db"), backend)
            job = JobControl("retry-test", "inventory", False, backend.name)
            attempts = []

            def interrupted_once(db, entity, byte_cast, control):
                attempts.append(entity)
                if len(attempts) == 2:
                    raise DatabaseConnectionLost("MariaDB: 2013")
                return measure_entity(db, entity, byte_cast, control)

            with patch("inventory.measure_entity", interrupted_once), self.assertLogs(level="WARNING") as logs:
                result = inventory.run({"mode": "all"}, job)
            self.assertEqual(attempts, ["sensor.other", "sensor.test", "sensor.test"])
            self.assertEqual(result["scanned"], 2)
            self.assertEqual(inventory.summary()["pending"], 0)
            self.assertIn("sensor.test", logs.output[0])

    def verify_inventory(self, backend):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.db"
            inventory = Inventory(History(path), backend)
            summary = inventory.summary()
            self.assertEqual((summary["total"], summary["pending"], summary["entries"]), (0, 0, 0))
            self.assertEqual(summary["missing"], [])
            self.assertIsNone(summary["oldest"])

            def start(mode, entity=None, **options):
                job = JobControl("inventory-test", "inventory", False, backend.name)
                return inventory.run({"mode": mode, "entities": entity, **options}, job)

            control = JobControl("batch-test", "inventory", False, backend.name)
            with backend.transaction(write=True) as db:
                db.execute("UPDATE states SET last_updated_ts = NULL WHERE state_id IN (1, 2)")
                db.execute("UPDATE states SET last_updated_ts = 3.125 WHERE state_id BETWEEN 3 AND 6")
                expected = report(db, [], [], ["sensor.test"], backend.byte_cast)
                expected_sizes = {
                    "entries": expected["entries"],
                    "logical_bytes": expected["logical_bytes"],
                    "stored_bytes": (expected["logical_bytes"] - expected["shared_reference_bytes"]
                                     + expected["shared_bytes"]),
                }
                for batch_size in (1, 3, 4):
                    self.assertEqual(measure_entity(db, "sensor.test", backend.byte_cast, control, batch_size),
                                     expected_sizes)
                db.execute("UPDATE states SET last_updated_ts = state_id WHERE state_id BETWEEN 1 AND 6")

            self.assertEqual(start("discover"), {"scanned": 0, "discovered": 2})
            summary = inventory.summary()
            self.assertEqual(summary["missing"], ["sensor.other", "sensor.test"])
            self.assertEqual(summary["entities"], [])
            self.assertEqual(inventory.list("", True, 0, "entity")["pending"], 2)
            self.assertEqual(inventory.list("sensor.test", True, 0, "entity")["entities"][0]["measured"], None)

            job = JobControl("cancel-inventory", "inventory", False, backend.name)
            measure = inventory.measure

            def stop_after_first(entity, control):
                measure(entity, control)
                control.cancel()

            with patch.object(inventory, "measure", stop_after_first), self.assertRaises(JobCancelled):
                inventory.run({"mode": "all"}, job)
            self.assertEqual(job.snapshot()["progress"]["done"], 1)
            self.assertEqual(inventory.list("", True, 0, "entity")["pending"], 1)
            summary = inventory.summary()
            self.assertEqual((summary["total"], summary["pending"], summary["entries"]), (2, 1, 1))
            self.assertEqual(summary["missing"], ["sensor.test"])
            self.assertEqual([row["entity"] for row in summary["entities"]], ["sensor.other"])

            inventory = Inventory(History(path), backend)
            self.assertEqual(start("missing"), {"scanned": 1, "discovered": 0})
            page = inventory.list("", False, 0, "entries")
            self.assertEqual([row["entries"] for row in page["entities"]], [9, 1])
            self.assertLess(page["entities"][0]["stored_bytes"], page["entities"][0]["logical_bytes"])
            self.assertEqual(page["pending"], 0)
            self.assertEqual(start("single", "sensor.test"), {"scanned": 1, "discovered": 0})
            inventory.set_mark("sensor.other", "small")
            with patch.object(backend, "transaction", side_effect=AssertionError("unexpected Recorder access")):
                summary = inventory.summary()
            self.assertEqual(summary["total"], 2)
            self.assertEqual(summary["entries"], 10)
            self.assertEqual(summary["logical_bytes"], 522)
            self.assertEqual(summary["stored_bytes"], 424)
            self.assertEqual({row["entity"] for row in summary["entities"]}, {"sensor.test", "sensor.other"})
            self.assertLessEqual(summary["oldest"], summary["newest"])
            self.assertEqual([row["entity"] for row in inventory.list("", False, 0, "entity")["entities"]],
                             ["sensor.test"])
            self.assertEqual(start("all"), {"scanned": 2, "discovered": 0})
            with inventory.history.connect() as db:
                db.execute("ALTER TABLE inventory RENAME COLUMN size_mark TO small")
            inventory = Inventory(History(path), backend)
            small = inventory.list("", False, 0, "entity", "small")
            self.assertEqual(small["small"], 1)
            self.assertEqual([row["entity"] for row in small["entities"]], ["sensor.other"])
            self.assertEqual(len(inventory.list("", False, 0, "entity", "all")["entities"]), 2)
            inventory.set_mark("sensor.other", "none")
            self.assertEqual(inventory.list("", False, 0, "entity", "small")["entities"], [])
            inventory.set_mark("sensor.test", "large")
            self.assertEqual(inventory.list("", False, 0, "entity")["large"], 1)
            self.assertEqual([row["entity"] for row in inventory.list("", False, 0, "entity", "large")["entities"]],
                             ["sensor.test"])
            inventory.set_mark("sensor.test", "small")
            self.assertEqual(inventory.list("", False, 0, "entity", "large")["entities"], [])
            inventory.set_mark("sensor.test", "medium")
            self.assertEqual(inventory.list("", False, 0, "entity")["medium"], 1)
            self.assertEqual([row["entity"] for row in inventory.list("", False, 0, "entity", "medium")["entities"]],
                             ["sensor.test"])
            self.assertEqual(inventory.list("", False, 0, "entity", "large")["entities"], [])
            inventory.set_mark("sensor.test", "large")
            self.assertEqual(start("single", "sensor.test")["scanned"], 1)
            with backend.transaction(write=True) as db:
                db.execute("INSERT INTO states VALUES (20, 1, 'growth', NULL, 1, 20, NULL, NULL, NULL, NULL)")
            filtered = {"search": "sensor.", "size": "large", "order": "size", "pending": False}
            with patch("inventory.PAGE_SIZE", 1):
                self.assertEqual(start("filtered", filters=filtered)["scanned"], 1)
            row = inventory.list("", False, 0, "size", "large")["entities"][0]
            self.assertEqual(row["mark"], "large")
            self.assertEqual(len(inventory.list("", False, 0, "size", "none,large")["entities"]), 2)
            self.assertEqual(inventory.list("", False, 0, "size", "empty")["entities"], [])
            with patch("inventory.PAGE_SIZE", 1):
                self.assertEqual(start("filtered", filters={**filtered, "size": "all"})["scanned"], 2)
            with backend.transaction(write=True) as db:
                db.execute("DELETE FROM states WHERE state_id = 20")
            with patch("inventory.PAGE_SIZE", 1):
                self.assertTrue(inventory.list("", False, 0, "size")["more"])
                self.assertEqual(inventory.list("", False, 1, "size")["entities"][0]["entity"], "sensor.other")
            self.assertEqual(inventory.clear_measurements(), 2)
            row = inventory.list("", False, 0, "size", "large")["entities"][0]
            self.assertEqual((row["entity"], row["mark"]), ("sensor.test", "large"))
            self.assertIsNone(row["entries"])
            self.assertEqual(inventory.coverage()["measured"], 0)
            self.assertEqual(run(backend, {"operation": "report"}, b"test-key", False)["entries"], 10)

    def verify_expand(self, backend):
        with backend.transaction(write=True) as db:
            db.execute("""
                INSERT INTO states_meta VALUES (3, 'sensor.ble_rssi_a'), (4, 'sensor.ble_rssi_ab'),
                    (5, 'sensor.blexrssi_a'), (6, 'sensor.ble_rssixa')
            """)
        self.assertEqual(expand_entities(backend, "sensor.ble_rssi_*, sensor.test\nsensor.ble_rssi_?"),
                         ["sensor.ble_rssi_a", "sensor.ble_rssi_ab", "sensor.test"])
        self.assertEqual(expand_entities(backend, "sensor.ble_rssi_?"), ["sensor.ble_rssi_a"])
        for value in ("sensor.none_*", "sensor.test", "sensor.%*", "sensor.ble_rssi_*,"):
            with self.assertRaises(RequestError):
                expand_entities(backend, value)
        with patch("recorder.MAX_ENTITIES", 1), self.assertRaisesRegex(RequestError, "tooManyExpandedEntities"):
            expand_entities(backend, "sensor.ble_rssi_*")

    def verify_purge(self, backend):
        selected = {"operation": "purge", "entities": "sensor.test"}
        with patch("recorder.time.time", return_value=86406), patch("recorder.queue_purge") as queue:
            one_day = {**selected, "keep_days": 1}
            preview = run(backend, one_day, b"test-key", True)
            self.assertEqual(preview["candidates"], 5)
            self.assertEqual(preview["entries"], 9)
            all_days = {**selected, "keep_days": 0}
            all_preview = run(backend, all_days, b"test-key", True)
            self.assertEqual(all_preview["candidates"], 9)
            queue.assert_not_called()

            for invalid in (
                {**selected, "entities": "", "keep_days": 0},
                {**selected, "entities": "sensor.test,sensor.other", "keep_days": 0},
                {**selected, "entities": "sensor.*", "keep_days": 0},
                {**selected, "keep_days": -1},
                {**selected, "keep_days": True},
                {**all_days, "start": 1},
                {**all_days, "token": preview["token"]},
                {**one_day, "entities": "sensor.other", "token": preview["token"]},
            ):
                with self.assertRaises(RequestError):
                    run(backend, invalid, b"test-key", True)
            with self.assertRaises(RequestError):
                run(backend, {**one_day, "token": preview["token"]}, b"test-key", False)
            queue.assert_not_called()
            self.assertEqual(run(backend, {**one_day, "token": preview["token"]}, b"test-key", True),
                             {"queued": True})
            queue.assert_called_once_with("sensor.test", 1)

    def verify_cancel(self, backend, slow_query):
        job = JobControl("cancel-test", "remove", True, backend.name)
        ready = threading.Event()

        def write_then_wait():
            with backend.transaction(write=True, control=job) as db:
                db.execute("UPDATE states SET state = 'temporary' WHERE state_id = 1")
                ready.set()
                db.execute(slow_query)

        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(write_then_wait)
            self.assertTrue(ready.wait(5))
            self.assertTrue(job.cancel())
            with self.assertRaises(JobCancelled):
                future.result(timeout=8)
        with backend.transaction(write=False) as db:
            rows, _ = db.execute("SELECT state FROM states WHERE state_id = 1")
        self.assertEqual(rows[0]["state"], "10")

    def test_sqlite(self):
        import sqlite3
        from contextlib import closing

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "recorder.db"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("PRAGMA foreign_keys = ON")
                seed(db.execute)
            backend = SQLite(path)
            self.verify_cancel(backend, """
                WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM n WHERE x < 1000000000)
                SELECT SUM(x) FROM n
            """)
            self.verify_repack(backend)
            self.verify_inventory(backend)
            self.verify_expand(backend)
            self.verify_purge(backend)
            self.verify_backend(backend)

    @unittest.skipUnless(os.environ.get("RECORDER_TEST_MARIADB_PORT"), "MariaDB test service is unavailable")
    def test_mariadb(self):
        import pymysql

        from database import MariaSession

        options = {
            "mariadb_host": "127.0.0.1",
            "mariadb_port": int(os.environ["RECORDER_TEST_MARIADB_PORT"]),
            "mariadb_database": "recorder_test",
            "mariadb_user": "recorder_test",
            "mariadb_password": "test-recorder-only",
        }
        with pymysql.connect(host=options["mariadb_host"], port=options["mariadb_port"],
                             database=options["mariadb_database"], user=options["mariadb_user"],
                             password=options["mariadb_password"], charset="utf8mb4") as connection:
            seed(MariaSession(connection).execute, " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4")
            connection.commit()
        backend = MariaDB(options)
        self.verify_cancel(backend, "SELECT SLEEP(30)")
        self.verify_repack(backend)
        self.verify_inventory(backend)
        self.verify_expand(backend)
        self.verify_purge(backend)
        self.verify_backend(backend)

    def test_persistent_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report-history.sqlite3"
            history = History(path)
            for operation in ("report", "simplify", "remove"):
                job = JobControl(operation, operation, False, "SQLite")
                history.start(job, {"operation": operation, "entities": "sensor.test"})
                self.assertFalse(history.delete(job.id))
                history.end(job.id, "completed", {"entries": 5, "token": "ephemeral"})
            job = JobControl("pending", "remove", True, "MariaDB")
            history.start(job, {})
            history = History(path)
            self.assertEqual(history.get("pending")["status"], "interrupted")
            self.assertEqual({entry["operation"] for entry in history.list(0)["entries"]},
                             {"report", "simplify", "remove"})
            self.assertEqual(history.get("simplify")["result"], {"entries": 5})
            self.assertTrue(history.delete("simplify"))
            self.assertIsNone(history.get("simplify"))
            self.assertIsNotNone(history.get("report"))
            pending = JobControl("running", "remove", True, "SQLite")
            history.start(pending, {"entities": "sensor.test"})
            self.assertEqual(history.clear(), 3)
            self.assertEqual([entry["id"] for entry in history.list(0)["entries"]], ["running"])
            self.assertEqual([entry["id"] for entry in history.list(0, "sensor.test")["entries"]], ["running"])

    def test_inventory_summary_ignores_pagination_and_other_catalogs(self):
        with tempfile.TemporaryDirectory() as directory:
            history = History(Path(directory) / "history.db")
            inventory = Inventory(history, SQLite(Path(directory) / "recorder.db"))
            with history.connect() as db:
                db.executemany("""
                    INSERT INTO inventory (catalog, entity, measured, entries, logical_bytes, stored_bytes, size_mark)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, [(inventory.key, f"sensor.item_{i}", i + 1, 1, 10, 5, 1) for i in range(35)])
                db.execute("INSERT INTO inventory (catalog, entity) VALUES (?, ?)", ("other", "sensor.other"))
            summary = inventory.summary()
            self.assertEqual(summary["total"], 35)
            self.assertEqual(summary["entries"], 35)
            self.assertEqual(summary["logical_bytes"], 350)
            self.assertEqual(summary["stored_bytes"], 175)
            self.assertEqual((summary["oldest"], summary["newest"]), (1, 35))
            with history.connect() as db:
                db.execute("UPDATE inventory SET stored_bytes = NULL WHERE entity = 'sensor.item_0'")
            summary = inventory.summary()
            self.assertEqual(summary["missing"], ["sensor.item_0"])
            self.assertEqual((summary["total"], summary["pending"], len(summary["entities"])), (35, 1, 34))
            self.assertEqual((summary["entries"], summary["logical_bytes"], summary["stored_bytes"]), (34, 340, 170))
            self.assertEqual(summary["oldest"], 2)

    def test_history_suggestions_index_new_and_existing_operations(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report-history.sqlite3"
            history = History(path)
            multi = JobControl("multi", "simplify", False, "SQLite")
            history.start(multi, {"entities": "sensor.exact, sensor.second"})
            history.end(multi.id, "completed", {"candidates": 2})
            all_entities = JobControl("all", "report", False, "SQLite")
            history.start(all_entities, {})
            history.end(all_entities.id, "completed", {"entities": [{"entity": "sensor.exact"}]})
            other = JobControl("other", "remove", True, "SQLite")
            history.start(other, {"entities": "sensor.exact_long"})
            history.end(other.id, "completed", {"deleted": 1})

            def picks(entity):
                return {entry["id"] for entry in history.list(0, entity)["entries"]}

            self.assertEqual(picks("sensor.exact"), {"all", "multi"})
            self.assertEqual(picks("sensor.exact_long"), {"other"})
            self.assertEqual(picks("sensor.missing"), set())

            with history.connect() as db:
                db.execute("DROP TABLE history_entities")
                db.execute("PRAGMA user_version = 0")
            history = History(path)
            self.assertEqual(picks("sensor.exact"), {"all", "multi"})
            self.assertTrue(history.delete("all"))
            self.assertEqual(picks("sensor.exact"), {"multi"})
            with history.connect() as db:
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM history_entities WHERE history_id = 'all'"
                ).fetchone()[0], 0)

    def test_purge_service_uses_literal_entity_match(self):
        with patch.dict(os.environ, {"SUPERVISOR_TOKEN": "test-token"}):
            with patch("ha_recorder.urlopen") as request:
                queue_purge("group.example", 0)
        sent = request.call_args.args[0]
        self.assertTrue(sent.full_url.endswith("/api/services/recorder/purge_entities"))
        self.assertEqual(json.loads(sent.data), {"entity_globs": ["group.example"], "keep_days": 0})
        self.assertEqual(sent.get_header("Authorization"), "Bearer test-token")

    def test_cleanup_flags_only_overlapping_previous_operations(self):
        with tempfile.TemporaryDirectory() as directory:
            history = History(Path(directory) / "history.db")

            def record(job_id, operation, start, payload, result, backend="SQLite", applying=False, status="completed"):
                job = JobControl(job_id, operation, applying, backend)
                job.started = start
                history.start(job, payload)
                with patch("jobs.time.time", return_value=start + 2.5):
                    history.end(job.id, status, result)

            record("overlap", "report", 100, {"start": 5, "end": 15},
                   {"entities": [{"entity": "sensor.a"}]})
            record("touches", "report", 110, {"entities": "sensor.a", "end": 10}, {"entries": 4})
            record("other-entity", "report", 120, {"entities": "sensor.b"}, {"entries": 4})
            record("other-backend", "report", 130, {"entities": "sensor.a"}, {"entries": 4}, backend="MariaDB")
            cleanup = {"entities": "sensor.a", "start": 10, "end": 20}
            record("empty-cleanup", "remove", 140, cleanup, {"deleted": 0}, applying=True)
            self.assertFalse(history.get("overlap")["stale"])

            record("cleanup", "remove", 150, cleanup, {"deleted": 1}, applying=True)
            self.assertTrue(history.get("overlap")["stale"])
            self.assertEqual(history.get("overlap")["duration"], 2.5)
            for job_id in ("touches", "other-entity", "other-backend", "cleanup"):
                self.assertFalse(history.get(job_id)["stale"], job_id)

            record("older", "report", 170, {"entities": "sensor.a", "start": 1}, {"entries": 1})
            record("recent", "report", 180, {"entities": "sensor.a", "start": 86400}, {"entries": 1})
            record("purge", "purge", 86450, {"entities": "sensor.a", "keep_days": 1},
                   {"queued": True}, applying=True, status="queued")
            self.assertTrue(history.get("older")["stale"])
            self.assertFalse(history.get("recent")["stale"])
            self.assertFalse(history.get("purge")["stale"])
            self.assertEqual(history.get("purge")["duration"], 2.5)

    def test_inventory_pause_resume_and_cancel(self):
        def wait_for_state(control, state):
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline and control.pause_state != state:
                time.sleep(.005)
            self.assertEqual(control.snapshot()["pause_state"], state)

        with ThreadPoolExecutor(max_workers=1) as worker:
            job = JobControl("pause", "inventory", False, "SQLite", pausable=True)
            job.prepare_scan(["sensor.first", "sensor.second", "sensor.third"])
            self.assertEqual(job.take_entity(), "sensor.first")
            self.assertTrue(job.set_paused(True))
            self.assertEqual(job.snapshot()["progress"]["entity"], "sensor.first")
            job.complete_entity()
            next_entity = worker.submit(job.take_entity)
            try:
                wait_for_state(job, "paused")
                self.assertFalse(next_entity.done())
                self.assertEqual(job.snapshot()["progress"]["done"], 1)
            finally:
                job.set_paused(False)
            self.assertEqual(next_entity.result(timeout=2), "sensor.second")
            self.assertEqual(job.snapshot()["progress"]["entity"], "sensor.second")

            self.assertTrue(job.set_paused(True))
            job.complete_entity()
            third = worker.submit(job.take_entity)
            try:
                wait_for_state(job, "paused")
            finally:
                job.cancel()
            with self.assertRaises(JobCancelled):
                third.result(timeout=2)
            self.assertFalse(job.set_paused(False))


    def test_inventory_priority_reorders_and_extends_queue_without_duplicates(self):
        job = JobControl("priority", "inventory", False, "SQLite", scannable=True)
        self.assertTrue(job.prioritize_entity("sensor.early"))
        job.prepare_scan(["sensor.early", "sensor.first", "sensor.second", "sensor.third"])
        self.assertEqual(job.take_entity(), "sensor.early")
        self.assertTrue(job.prioritize_entity("sensor.early"))
        self.assertTrue(job.prioritize_entity("sensor.third"))
        self.assertEqual(job.snapshot()["next_entity"], "sensor.third")
        self.assertEqual(job.snapshot()["progress"]["total"], 4)
        job.complete_entity()

        self.assertEqual(job.take_entity(), "sensor.third")
        self.assertTrue(job.prioritize_entity("sensor.early"))
        self.assertEqual(job.snapshot()["progress"]["total"], 5)
        job.complete_entity()
        for entity in ("sensor.early", "sensor.first", "sensor.second"):
            self.assertEqual(job.take_entity(), entity)
            job.complete_entity()
        self.assertIsNone(job.take_entity())
        self.assertFalse(job.prioritize_entity("sensor.late"))
        self.assertEqual(job.snapshot()["progress"], {"done": 5, "total": 5, "entity": None})
