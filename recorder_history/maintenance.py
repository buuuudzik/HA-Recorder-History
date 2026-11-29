"""Check temporary disk headroom before requesting a Recorder repack."""

import json
import logging
import math
import shutil
import time
from datetime import datetime

from database import DatabaseError, MariaDB, RequestError, SQLite
from ha_recorder import queue_repack, read_entity_state
from recorder import ENTITY_ID, number

RESERVE_BYTES = 512 * 1024 * 1024
MAX_KEEP_DAYS = 365000
MAX_SENSOR_AGE = 300
OPTIMIZATION_ORDER = ("events", "event_data", "state_attributes", "statistics_short_term", "states")
BYTE_UNITS = {"B": 1, "kB": 1000, "KB": 1000, "MB": 1000**2, "GB": 1000**3, "TB": 1000**4,
              "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}


def sensor_free_bytes(entity, now):
    try:
        state = read_entity_state(entity)
        updated = state.get("last_reported") or state["last_updated"]
        observed = datetime.fromisoformat(updated)
        if observed.utcoffset() is None:
            raise ValueError
        age = now - observed.timestamp()
        value = float(state["state"]) * BYTE_UNITS[state["attributes"]["unit_of_measurement"]]
        if not -10 <= age <= MAX_SENSOR_AGE or not math.isfinite(value) or not 0 <= value <= 2**63 - 1:
            raise ValueError
        return int(value)
    except (AttributeError, KeyError, OSError, TypeError, ValueError, OverflowError):
        raise RequestError("repackSensorInvalid") from None


def database_size(backend, control=None):
    if isinstance(backend, SQLite):
        with backend.transaction(write=False, control=control, finalize=False):
            pass
        path = backend.path
        try:
            allocated = path.stat().st_size
            for suffix in ("-wal", "-journal"):
                try:
                    allocated += path.with_name(path.name + suffix).stat().st_size
                except FileNotFoundError:
                    pass
        except OSError:
            raise RequestError("repackSpaceUnavailable") from None
        return allocated
    if isinstance(backend, MariaDB):
        with backend.transaction(write=False, control=control, finalize=False) as db:
            rows, _ = db.execute("""
                SELECT SUM(COALESCE(DATA_LENGTH,0) + COALESCE(INDEX_LENGTH,0)) AS allocated
                FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'
            """)
        return int(rows[0]["allocated"] or 0)
    raise RequestError("repackSpaceUnavailable")


class Repack:
    def __init__(self, backend, cleanup, options):
        self.backend = backend
        self.cleanup = cleanup
        self.sensors = {
            "repackDataDisk": options.get("repack_data_free_sensor"),
            "repackTempDisk": options.get("repack_temp_free_sensor"),
        }

    @staticmethod
    def table_sizes(db):
        rows, _ = db.execute("""
            SELECT TABLE_NAME AS name,
                   COALESCE(DATA_LENGTH, 0) + COALESCE(INDEX_LENGTH, 0) AS allocated
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'
            ORDER BY allocated DESC, name
        """)
        return [{"name": row["name"], "allocated": int(row["allocated"])} for row in rows]

    def space(self, control=None, table=None):
        tables = []
        if table is not None and not isinstance(self.backend, MariaDB):
            raise RequestError("repackTableUnavailable")
        if isinstance(self.backend, MariaDB) and (control is None or table is not None):
            with self.backend.transaction(write=False, control=control, finalize=False) as db:
                tables = self.table_sizes(db)
            if table is None:
                allocated = sum(item["allocated"] for item in tables)
            else:
                selected = next((item for item in tables if item["name"] == table), None)
                if selected is None:
                    raise RequestError("repackTableUnavailable")
                allocated = selected["allocated"]
        else:
            allocated = database_size(self.backend, control)
        if isinstance(self.backend, SQLite):
            try:
                free = shutil.disk_usage(self.backend.path.parent).free
            except OSError:
                raise RequestError("repackSpaceUnavailable") from None
            volumes = [{"label": "repackDataDisk", "free": free}]
        else:
            values = {}
            volumes = []
            now = time.time()
            valid = all(isinstance(entity, str) and ENTITY_ID.fullmatch(entity) for entity in self.sensors.values())
            if not valid:
                return self.result(allocated, volumes, "repackSensorsRequired", tables)
            for label, entity in self.sensors.items():
                if control:
                    control.check()
                if entity not in values:
                    try:
                        values[entity] = sensor_free_bytes(entity, now)
                    except RequestError:
                        values[entity] = None
                volumes.append({"label": label, "free": values[entity], "sensor": entity})
            if any(volume["free"] is None for volume in volumes):
                return self.result(allocated, volumes, "repackSensorInvalid", tables)
        return self.result(allocated, volumes, tables=tables)

    def result(self, allocated, volumes, reason=None, tables=None):
        required = 2 * allocated + RESERVE_BYTES
        if not reason:
            if allocated <= 0:
                reason = "repackSpaceUnavailable"
            elif any(volume["free"] < required for volume in volumes):
                reason = "repackLowSpace"
            elif not self.cleanup:
                reason = "cleanupForbidden"
        return {"backend": self.backend.name, "allocated": allocated, "required": required,
                "volumes": volumes, "ready": reason is None, "reason": reason, "tables": (tables or [])[:10], "table_options": [item["name"] for item in tables or []]}

    def reclaimable_space(self):
        try:
            with self.backend.transaction(write=False) as db:
                if isinstance(self.backend, SQLite):
                    rows, _ = db.execute("SELECT freelist_count * page_size AS unused FROM pragma_freelist_count(), pragma_page_size()")
                else:
                    rows, _ = db.execute("""
                        SELECT COALESCE(SUM(t.DATA_FREE), 0) AS unused
                        FROM information_schema.TABLES t
                        JOIN information_schema.INNODB_SYS_TABLES i
                          ON i.NAME = CONCAT(t.TABLE_SCHEMA, '/', t.TABLE_NAME)
                        WHERE t.TABLE_SCHEMA = DATABASE() AND t.ENGINE = 'InnoDB' AND i.SPACE <> 0
                    """)
                return int(rows[0]["unused"])
        except DatabaseError as error:
            if str(error) in ("MariaDB: 1142", "MariaDB: 1227"):
                return None
            raise

    def disk_history(self, start, end, data_only=False):
        if not 0 <= start < end <= 253402300799 or end - start > 26 * 3600:
            raise RequestError("invalidRange")
        sensors = {entity: label for label, entity in reversed(tuple(self.sensors.items()))
                   if isinstance(entity, str) and ENTITY_ID.fullmatch(entity)
                   and (not data_only or label == "repackDataDisk")}
        if not sensors:
            return []
        series = []
        with self.backend.transaction(write=False) as db:
            for entity, label in sensors.items():
                buckets = {}
                with db.stream("""
                    SELECT s.last_updated_ts AS ts, s.state, COALESCE(a.shared_attrs, s.attributes) AS attrs
                    FROM states s JOIN states_meta m USING (metadata_id)
                    LEFT JOIN state_attributes a USING (attributes_id)
                    WHERE m.entity_id = ? AND s.last_updated_ts >= ? AND s.last_updated_ts < ?
                    ORDER BY s.last_updated_ts, s.state_id
                """, (entity, start, end)) as rows:
                    for row in rows:
                        value = number(row["state"])
                        if value is None or value < 0:
                            continue
                        try:
                            unit = json.loads(row["attrs"])["unit_of_measurement"]
                            size = int(value * BYTE_UNITS[unit])
                        except (ValueError, KeyError, TypeError, OverflowError):
                            continue
                        if size <= 2**63 - 1:
                            buckets[int((row["ts"] - start) / 900)] = {"ts": row["ts"], "free": size}
                if buckets:
                    series.append({"entity": entity, "label": label, "points": list(buckets.values())})
        return series

    def optimize_table(self, table, control):
        with self.backend.transaction(write=True, control=control, finalize=False) as db:
            if not any(item["name"] == table for item in self.table_sizes(db)):
                raise RequestError("repackTableUnavailable")
            if control.cancellable:
                control.finish()
            with control.phase("repackOptimizing"):
                result = db.optimize_table(table)
            if (any(row["Msg_type"].lower() == "error" for row in result)
                    or not any(row["Msg_type"].lower() == "status" and row["Msg_text"] == "OK" for row in result)):
                logging.warning("Job %s: OPTIMIZE TABLE for %s did not finish successfully: %s",
                                control.id, table, result)
                raise RequestError("repackOptimizeFailed")

    def optimize_sequence(self, control):
        if not isinstance(self.backend, MariaDB):
            raise RequestError("repackTableUnavailable")
        with self.backend.transaction(write=False, control=control, finalize=False) as db:
            available = {item["name"] for item in self.table_sizes(db)}
        tables = [table for table in OPTIMIZATION_ORDER if table in available]
        if not tables:
            raise RequestError("repackTableUnavailable")
        optimized = []
        for table in tables:
            control.maintenance_progress = {"table": table, "done": len(optimized), "total": len(tables)}
            try:
                with control.phase("repackChecking"):
                    check = self.space(control, table)
                    if not check["ready"]:
                        raise RequestError(check["reason"])
                self.optimize_table(table, control)
            except (RequestError, DatabaseError) as exc:
                if not optimized:
                    raise
                return {"repack": True, "optimized_tables": optimized, "stopped_at": table,
                        "maintenance_error": str(exc) if isinstance(exc, RequestError) else "databaseError",
                        "detail": str(exc) if isinstance(exc, DatabaseError) else None}
            optimized.append(table)
        return {"repack": True, "optimized_tables": optimized}

    def run(self, payload, control):
        if not self.cleanup:
            raise RequestError("cleanupForbidden")
        if payload.get("confirmed") is not True:
            raise RequestError("repackConfirmationRequired")
        if payload.get("sequence") is True:
            return self.optimize_sequence(control)
        table = payload.get("table")
        days = payload.get("keep_days")
        if table is None:
            if type(days) is not int or not 1 <= days <= MAX_KEEP_DAYS:
                raise RequestError("invalidRepackDays")
        elif not isinstance(self.backend, MariaDB) or not isinstance(table, str) or not 1 <= len(table) <= 64:
            raise RequestError("repackTableUnavailable")
        override = payload.get("override_space_check", False)
        if type(override) is not bool:
            raise RequestError("invalidData")
        if override:
            logging.warning("Job %s: disk space verification explicitly bypassed for this maintenance request", control.id)
        else:
            with control.phase("repackChecking"):
                check = self.space(control, table)
                if not check["ready"]:
                    raise RequestError(check["reason"])
                logging.info("Job %s: repack preflight passed; required=%s bytes free=%s",
                             control.id, check["required"], [volume["free"] for volume in check["volumes"]])
        if table is not None:
            self.optimize_table(table, control)
            return {"repack": True, "optimized_table": table}
        control.finish()
        with control.phase("repackSubmitting"):
            queue_repack(days)
        return {"queued": True, "repack": True}
