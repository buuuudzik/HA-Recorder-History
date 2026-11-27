"""Maintain a saved measurement for each Recorder entity."""

import json
import time

from database import RequestError
from recorder import ENTITY_ID, report

MODES = ("all", "discover", "missing", "single")
PAGE_SIZE = 30
MARKS = {"none": 0, "small": 1, "large": 2}


class Inventory:
    def __init__(self, history, backend):
        self.history = history
        self.backend = backend
        self.key = json.dumps(backend.catalog_key())
        with history.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS inventory (
                    catalog TEXT NOT NULL, entity TEXT NOT NULL, measured REAL,
                    entries INTEGER, logical_bytes INTEGER, stored_bytes INTEGER,
                    size_mark INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (catalog, entity)
                ) WITHOUT ROWID
            """)

            columns = {row["name"] for row in db.execute("PRAGMA table_info(inventory)")}
            if "small" in columns:
                db.execute("ALTER TABLE inventory RENAME COLUMN small TO size_mark")
            elif "size_mark" not in columns:
                db.execute("ALTER TABLE inventory ADD COLUMN size_mark INTEGER NOT NULL DEFAULT 0")

    def set_mark(self, entity, mark):
        if (not isinstance(entity, str) or not ENTITY_ID.fullmatch(entity)
                or not isinstance(mark, str) or mark not in MARKS):
            raise RequestError("invalidData")
        with self.history.connect() as db:
            updated = db.execute("UPDATE inventory SET size_mark = ? WHERE catalog = ? AND entity = ?",
                                 (MARKS[mark], self.key, entity)).rowcount
            if not updated:
                raise RequestError("inventoryEntityMissing")

    def list(self, search, pending, offset, order, size="regular"):
        escaped = search.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        condition = "catalog = ? AND entity LIKE ? ESCAPE '!'"
        if pending:
            condition += " AND measured IS NULL"
        condition += {"regular": " AND size_mark != 1", "all": "", "small": " AND size_mark = 1",
                      "large": " AND size_mark = 2"}[size]
        order_by = {"entity": "entity", "entries": "entries DESC, entity",
                    "size": "logical_bytes DESC, entity"}[order]
        with self.history.connect() as db:
            db.execute("BEGIN")
            rows = db.execute(f"""
                SELECT entity, measured, entries, logical_bytes, stored_bytes,
                    CASE size_mark WHEN 1 THEN 'small' WHEN 2 THEN 'large' ELSE 'none' END AS mark
                FROM inventory WHERE {condition}
                ORDER BY {order_by} LIMIT ? OFFSET ?
            """, (self.key, f"%{escaped}%", PAGE_SIZE + 1, offset)).fetchall()
            totals = db.execute("""
                SELECT COUNT(*) AS total, COUNT(measured) AS measured,
                    COUNT(CASE WHEN size_mark = 1 THEN 1 END) AS small,
                    COUNT(CASE WHEN size_mark = 2 THEN 1 END) AS large
                FROM inventory WHERE catalog = ?
            """, (self.key,)).fetchone()
        return {"entities": [dict(row) for row in rows[:PAGE_SIZE]], "more": len(rows) > PAGE_SIZE,
                "total": totals["total"], "pending": totals["total"] - totals["measured"],
                "small": totals["small"], "large": totals["large"]}

    def discover(self, control):
        with self.backend.transaction(write=False, control=control, finalize=False) as db:
            rows, _ = db.execute("SELECT entity_id FROM states_meta WHERE entity_id IS NOT NULL ORDER BY entity_id")
        entities = [row["entity_id"] for row in rows if ENTITY_ID.fullmatch(row["entity_id"])]
        with self.history.connect() as db:
            control.check()
            previous = {row["entity"]: row["measured"] for row in db.execute(
                "SELECT entity, measured FROM inventory WHERE catalog = ?", (self.key,)
            )}
            added = [entity for entity in entities if entity not in previous]
            db.executemany("INSERT OR IGNORE INTO inventory (catalog, entity) VALUES (?, ?)",
                           ((self.key, entity) for entity in added))
        return entities, [entity for entity in entities if previous.get(entity) is None], len(added)

    def measure(self, entity, control):
        with self.backend.transaction(write=False, control=control, finalize=False) as db:
            result = report(db, [], [], [entity], self.backend.byte_cast)
        control.check()
        stored = result["logical_bytes"] - result["shared_reference_bytes"] + result["shared_bytes"]
        with self.history.connect() as db:
            db.execute("""
                INSERT INTO inventory (catalog, entity, measured, entries, logical_bytes, stored_bytes)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (catalog, entity) DO UPDATE SET
                    measured = excluded.measured, entries = excluded.entries,
                    logical_bytes = excluded.logical_bytes, stored_bytes = excluded.stored_bytes
            """, (self.key, entity, time.time(), result["entries"], result["logical_bytes"], stored))

    def run(self, payload, control):
        mode = payload.get("mode")
        if mode not in MODES or "token" in payload:
            raise RequestError("invalidOperation")
        if mode == "single":
            entity = payload.get("entities")
            if not isinstance(entity, str) or not ENTITY_ID.fullmatch(entity):
                raise RequestError("invalidEntities")
            selected, discovered = [entity], 0
        else:
            with control.phase("inventoryDiscovering" if mode == "discover" else "inventoryCollecting"):
                all_entities, pending, discovered = self.discover(control)
            selected = {"all": all_entities, "missing": pending, "discover": []}[mode]
        if mode == "discover":
            control.finish()
        else:
            control.prepare_scan(selected)
            with control.phase("inventoryScanning"):
                while (entity := control.take_entity()) is not None:
                    self.measure(entity, control)
                    control.complete_entity()
        return {"scanned": control.entities_done, "discovered": discovered}
