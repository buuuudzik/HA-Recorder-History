"""Exercise byte accounting and cleanup against both Recorder backends."""

import os
import tempfile
import unittest
from pathlib import Path

from database import MariaDB, RequestError, SQLite
from recorder import run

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
        def query(operation, cleanup=True, **params):
            return run(backend, {"operation": operation, **params}, b"test-key", cleanup)

        report = query("report")
        self.assertEqual(report["entries"], 10)
        self.assertEqual(report["shared_bytes"], 28)
        self.assertEqual(report["shared_reference_bytes"], 140)
        self.assertEqual(report["logical_bytes"], 522)
        filtered = query("report", entities="sensor.test,sensor.none", start=2, end=3)
        self.assertEqual([row["entries"] for row in filtered["entities"]], [1, 0])

        simplify = {"entities": "sensor.test", "delta": "0.1"}
        preview = query("simplify", **simplify)
        self.assertEqual([row["ts"] for row in preview["sample"]], [2, 6])
        with self.assertRaises(RequestError):
            query("simplify", cleanup=False, token=preview["token"], **simplify)
        with backend.transaction(write=True) as db:
            db.execute("UPDATE states SET state='11' WHERE state_id=2")
        with self.assertRaises(RequestError):
            query("simplify", token=preview["token"], **simplify)
        self.assertEqual(query("report")["entries"], 10)
        preview = query("simplify", **simplify)
        self.assertEqual(query("simplify", token=preview["token"], **simplify), {"deleted": 1})

        remove = {"entities": "sensor.test", "state": "unavailable"}
        preview = query("remove", **remove)
        self.assertEqual([row["ts"] for row in preview["sample"]], [5])
        self.assertEqual(query("remove", token=preview["token"], **remove), {"deleted": 1})
        with backend.transaction(write=False) as db:
            rows, _ = db.execute("SELECT state_id, state, old_state_id FROM states ORDER BY state_id")
            self.assertEqual([row["state_id"] for row in rows], [1, 2, 3, 4, 7, 8, 9, 10])
            self.assertEqual(rows[4]["state"], "Unavailable")
            self.assertIsNone(rows[4]["old_state_id"])
            self.assertEqual(rows[6]["state"], "unavailable")

    def test_sqlite(self):
        import sqlite3
        from contextlib import closing

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "recorder.db"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("PRAGMA foreign_keys = ON")
                seed(db.execute)
            self.verify_backend(SQLite(path))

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
        self.verify_backend(MariaDB(options))
