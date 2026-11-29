"""Maintain a saved measurement for each Recorder entity."""

import json
import logging
import time

from database import DatabaseConnectionLost, RequestError
from recorder import ENTITY_ID, measure_entity

MODES = ("all", "discover", "missing", "single", "filtered")
PAGE_SIZE = 30
MARKS = {"none": 0, "small": 1, "large": 2, "medium": 3}
ORDER_BY = {"entity": "entity", "entries": "entries DESC, entity",
            "size": "logical_bytes DESC, entity", "growth": "(stored_bytes - baseline_bytes) DESC, entity"}
SIZE_FILTER = {"regular": " AND size_mark != 1", "all": "", "small": " AND size_mark = 1",
               "large": " AND size_mark = 2", "medium": " AND size_mark = 3"}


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
                    baseline_measured REAL, baseline_entries INTEGER, baseline_bytes INTEGER,
                    PRIMARY KEY (catalog, entity)
                ) WITHOUT ROWID
            """)

            columns = {row["name"] for row in db.execute("PRAGMA table_info(inventory)")}
            if "small" in columns:
                db.execute("ALTER TABLE inventory RENAME COLUMN small TO size_mark")
            elif "size_mark" not in columns:
                db.execute("ALTER TABLE inventory ADD COLUMN size_mark INTEGER NOT NULL DEFAULT 0")
            for column, data_type in (("baseline_measured", "REAL"), ("baseline_entries", "INTEGER"),
                                      ("baseline_bytes", "INTEGER")):
                if column not in columns:
                    db.execute(f"ALTER TABLE inventory ADD COLUMN {column} {data_type}")

    def set_mark(self, entity, mark):
        if (not isinstance(entity, str) or not ENTITY_ID.fullmatch(entity)
                or not isinstance(mark, str) or mark not in MARKS):
            raise RequestError("invalidData")
        with self.history.connect() as db:
            updated = db.execute("UPDATE inventory SET size_mark = ? WHERE catalog = ? AND entity = ?",
                                 (MARKS[mark], self.key, entity)).rowcount
            if not updated:
                raise RequestError("inventoryEntityMissing")

    @staticmethod
    def filter_sql(search, pending, order, size):
        if (not isinstance(search, str) or len(search) > 255 or type(pending) is not bool
                or not isinstance(order, str) or order not in ORDER_BY
                or not isinstance(size, str) or size not in SIZE_FILTER):
            raise RequestError("invalidData")
        escaped = search.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        condition = "catalog = ? AND entity LIKE ? ESCAPE '!'"
        if pending:
            condition += " AND measured IS NULL"
        return condition + SIZE_FILTER[size], f"%{escaped}%", ORDER_BY[order]

    def list(self, search, pending, offset, order, size="regular"):
        condition, pattern, order_by = self.filter_sql(search, pending, order, size)
        with self.history.connect() as db:
            db.execute("BEGIN")
            rows = db.execute(f"""
                SELECT entity, measured, entries, logical_bytes, stored_bytes,
                    baseline_measured, entries - baseline_entries AS entries_change,
                    stored_bytes - baseline_bytes AS bytes_change,
                    CASE size_mark WHEN 1 THEN 'small' WHEN 2 THEN 'large'
                        WHEN 3 THEN 'medium' ELSE 'none' END AS mark
                FROM inventory WHERE {condition}
                ORDER BY {order_by} LIMIT ? OFFSET ?
            """, (self.key, pattern, PAGE_SIZE + 1, offset)).fetchall()
            totals = db.execute("""
                SELECT COUNT(*) AS total, COUNT(measured) AS measured,
                    COUNT(CASE WHEN size_mark = 1 THEN 1 END) AS small,
                    COUNT(CASE WHEN size_mark = 2 THEN 1 END) AS large,
                    COUNT(CASE WHEN size_mark = 3 THEN 1 END) AS medium
                FROM inventory WHERE catalog = ?
            """, (self.key,)).fetchone()
        return {"entities": [dict(row) for row in rows[:PAGE_SIZE]], "more": len(rows) > PAGE_SIZE,
                "total": totals["total"], "pending": totals["total"] - totals["measured"],
                "small": totals["small"], "medium": totals["medium"], "large": totals["large"]}

    def entity_ids(self):
        with self.history.connect() as db:
            rows = db.execute("SELECT entity FROM inventory WHERE catalog = ? ORDER BY entity", (self.key,))
            return [row["entity"] for row in rows]

    def largest_measurements(self):
        with self.history.connect() as db:
            rows = db.execute("""
                SELECT entity, entries, stored_bytes FROM inventory
                WHERE catalog = ? AND measured IS NOT NULL AND stored_bytes > 0
                ORDER BY stored_bytes DESC, entity LIMIT 8
            """, (self.key,))
            return [dict(row) for row in rows]

    def measurements(self, entities):
        identifiers = sorted(set(entities))
        measured = {}
        with self.history.connect() as db:
            for start in range(0, len(identifiers), 500):
                batch = identifiers[start:start + 500]
                placeholders = ",".join("?" for _ in batch)
                rows = db.execute(f"""
                    SELECT entity, measured, entries, stored_bytes
                    FROM inventory
                    WHERE catalog = ? AND entity IN ({placeholders})
                      AND measured IS NOT NULL AND entries IS NOT NULL AND stored_bytes IS NOT NULL
                """, (self.key, *batch))
                measured.update((row["entity"], dict(row)) for row in rows)
        return measured

    def summary(self):
        with self.history.connect() as db:
            db.execute("BEGIN")
            rows = db.execute("""
                SELECT entity, measured, entries, logical_bytes, stored_bytes
                FROM inventory WHERE catalog = ? ORDER BY logical_bytes DESC, entity
            """, (self.key,)).fetchall()
        entities, missing = [], []
        for row in rows:
            if any(row[column] is None for column in ("measured", "entries", "logical_bytes", "stored_bytes")):
                missing.append(row["entity"])
            else:
                entities.append(dict(row))
        return {
            "total": len(rows), "pending": len(missing), "missing": sorted(missing), "entities": entities,
            "entries": sum(row["entries"] for row in entities),
            "logical_bytes": sum(row["logical_bytes"] for row in entities),
            "stored_bytes": sum(row["stored_bytes"] for row in entities),
            "oldest": min((row["measured"] for row in entities), default=None),
            "newest": max((row["measured"] for row in entities), default=None),
        }

    def filtered_entities(self, filters):
        if not isinstance(filters, dict):
            raise RequestError("invalidData")
        condition, pattern, order_by = self.filter_sql(
            filters.get("search", ""), filters.get("pending", False),
            filters.get("order", "entity"), filters.get("size", "regular")
        )
        with self.history.connect() as db:
            return [row["entity"] for row in db.execute(f"""
                SELECT entity FROM inventory WHERE {condition} ORDER BY {order_by}
            """, (self.key, pattern))]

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
        for attempt in (1, 2):
            control.check()
            started = time.monotonic()
            control.update_measurement("inventoryPreparingMeasurement", attempt=attempt)
            try:
                with self.backend.transaction(write=False, control=control, finalize=False) as db:
                    result = measure_entity(db, entity, self.backend.byte_cast, control)
                break
            except DatabaseConnectionLost as error:
                logging.warning("Job %s: inventory measurement for %s lost its connection after %.1fs "
                                "(attempt %s/2, %s)", control.id, entity, time.monotonic() - started,
                                attempt, error)
                if attempt == 2:
                    raise
        control.check()
        stored = result["stored_bytes"]
        control.update_measurement("inventorySavingMeasurement", entries=result["entries"], stored_bytes=stored)
        measured = time.time()
        with self.history.connect() as db:
            db.execute("""
                INSERT INTO inventory (catalog, entity, measured, entries, logical_bytes, stored_bytes)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (catalog, entity) DO UPDATE SET
                    measured = excluded.measured, entries = excluded.entries,
                    logical_bytes = excluded.logical_bytes, stored_bytes = excluded.stored_bytes
            """, (self.key, entity, measured, result["entries"], result["logical_bytes"], stored))
            if control.current_baseline:
                db.execute("""
                    UPDATE inventory SET baseline_measured = ?, baseline_entries = ?, baseline_bytes = ?
                    WHERE catalog = ? AND entity = ?
                """, (measured, result["entries"], stored, self.key, entity))

    def run(self, payload, control):
        mode = payload.get("mode")
        baseline = payload.get("baseline", False)
        if (mode not in MODES or "token" in payload or type(baseline) is not bool
                or (baseline and mode != "single")):
            raise RequestError("invalidOperation")
        if mode == "single":
            entity = payload.get("entities")
            if not isinstance(entity, str) or not ENTITY_ID.fullmatch(entity):
                raise RequestError("invalidEntities")
            selected, discovered = [entity], 0
        elif mode == "filtered":
            with control.phase("inventoryCollecting"):
                selected, discovered = self.filtered_entities(payload.get("filters")), 0
        else:
            with control.phase("inventoryDiscovering" if mode == "discover" else "inventoryCollecting"):
                all_entities, pending, discovered = self.discover(control)
            selected = {"all": all_entities, "missing": pending, "discover": []}[mode]
        if mode == "discover":
            control.finish()
        else:
            control.prepare_scan(selected, baseline=baseline)
            with control.phase("inventoryScanning"):
                while (entity := control.take_entity()) is not None:
                    self.measure(entity, control)
                    control.complete_entity()
        return {"scanned": control.entities_done, "discovered": discovered}
