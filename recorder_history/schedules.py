"""Persistent cleanup schedules using local calendar dates."""

import json
import time
from datetime import date, datetime, time as clock_time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from database import RequestError
from recorder import cleanup_options, parse_scope


def next_run(rule, after):
    zone = ZoneInfo(rule["timezone"])
    local = datetime.fromtimestamp(after, zone)
    at = clock_time.fromisoformat(rule["time"])
    mode = rule["repeat"]
    first = date.fromisoformat(rule["date"]) if mode == "once" else local.date()
    for offset in range(1 if mode == "once" else 370):
        day = first + timedelta(days=offset)
        if mode == "weekly" and day.weekday() != rule["weekday"]:
            continue
        if mode == "monthly" and day.day != rule["monthday"]:
            continue
        target = datetime.combine(day, at, zone)
        stamp = target.timestamp()
        if stamp > after and datetime.fromtimestamp(stamp, zone).replace(tzinfo=None) == target.replace(tzinfo=None):
            return stamp
    return None


class Schedules:
    def __init__(self, history):
        self.history = history
        with history.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS cleanup_schedules (
                    id TEXT PRIMARY KEY, definition TEXT NOT NULL, enabled INTEGER NOT NULL, due REAL
                )
            """)

    @staticmethod
    def decode(row):
        return {**json.loads(row["definition"]), "id": row["id"],
                "enabled": bool(row["enabled"]), "due": row["due"]}

    def list(self):
        with self.history.connect() as db:
            rows = db.execute("SELECT * FROM cleanup_schedules ORDER BY due IS NULL, due, id")
            return [self.decode(row) for row in rows]

    def get(self, identifier):
        if not isinstance(identifier, str):
            raise RequestError("scheduleMissing")
        with self.history.connect() as db:
            row = db.execute("SELECT * FROM cleanup_schedules WHERE id = ?", (identifier,)).fetchone()
        if row is None:
            raise RequestError("scheduleMissing")
        return self.decode(row)

    def save(self, payload):
        name = payload.get("name")
        rule = payload.get("rule")
        scope = payload.get("scope")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100 or not isinstance(rule, dict) or not isinstance(scope, dict):
            raise RequestError("invalidSchedule")
        operation = scope.get("operation")
        if operation not in ("simplify", "purge"):
            raise RequestError("invalidOperation")
        _, _, entities = parse_scope(scope)
        if len(entities) != 1:
            raise RequestError("scheduleOneEntity")
        options = {"operation": operation, "entities": entities[0]}
        if type(scope.get("keep_days")) is not int or not 0 <= scope["keep_days"] <= 365000:
            raise RequestError("invalidKeepDays")
        options["keep_days"] = scope["keep_days"]
        all_history = scope.get("all_history", operation == "simplify" and scope["keep_days"] == 0)
        if type(all_history) is not bool or (all_history and operation != "simplify"):
            raise RequestError("scheduleAllSimplifyOnly")
        if operation == "simplify":
            if not all_history and scope["keep_days"] == 0:
                raise RequestError("invalidKeepDays")
            options.update(delta=scope.get("delta"), extra_state=scope.get("extra_state", ""),
                           all_history=all_history)
            cleanup_options(operation, options)
        repeat = rule.get("repeat")
        if repeat not in ("once", "daily", "weekly", "monthly"):
            raise RequestError("invalidSchedule")
        try:
            clean_rule = {"repeat": repeat, "timezone": ZoneInfo(rule["timezone"]).key,
                          "time": clock_time.fromisoformat(rule["time"]).strftime("%H:%M")}
            if repeat == "once":
                clean_rule["date"] = date.fromisoformat(rule["date"]).isoformat()
            if repeat == "weekly":
                if type(rule["weekday"]) is not int or not 0 <= rule["weekday"] <= 6:
                    raise ValueError
                clean_rule["weekday"] = rule["weekday"]
            if repeat == "monthly":
                if type(rule["monthday"]) is not int or not 1 <= rule["monthday"] <= 31:
                    raise ValueError
                clean_rule["monthday"] = rule["monthday"]
            due = next_run(clean_rule, time.time())
        except (KeyError, TypeError, ValueError, OverflowError, ZoneInfoNotFoundError):
            raise RequestError("invalidSchedule") from None
        if due is None:
            raise RequestError("invalidScheduleTime")
        identifier = payload.get("id")
        existing = self.get(identifier) if identifier else None
        identifier = existing["id"] if existing else uuid4().hex
        enabled = existing["enabled"] if existing else True
        definition = {"name": name.strip(), "rule": clean_rule, "scope": options}
        with self.history.connect() as db:
            db.execute("INSERT OR REPLACE INTO cleanup_schedules VALUES (?, ?, ?, ?)",
                       (identifier, json.dumps(definition), enabled, due if enabled else None))
        return self.get(identifier)

    def enable(self, schedule, enabled):
        due = next_run(schedule["rule"], time.time()) if enabled else None
        if enabled and due is None:
            raise RequestError("invalidScheduleTime")
        with self.history.connect() as db:
            db.execute("UPDATE cleanup_schedules SET enabled = ?, due = ? WHERE id = ?",
                       (enabled, due, schedule["id"]))

    def delete(self, schedule):
        with self.history.connect() as db:
            db.execute("DELETE FROM cleanup_schedules WHERE id = ?", (schedule["id"],))

    def due(self, now):
        with self.history.connect() as db:
            row = db.execute("""
                SELECT * FROM cleanup_schedules WHERE enabled = 1 AND due <= ? ORDER BY due LIMIT 1
            """, (now,)).fetchone()
        return self.decode(row) if row else None
