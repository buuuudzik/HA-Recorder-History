"""Persistent cleanup schedules using local calendar dates."""

import json
import time
from datetime import date, datetime, time as clock_time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from database import RequestError
from recorder import cleanup_options, number, parse_scope, states_to_remove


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


def clean_rule(rule):
    repeat = rule["repeat"]
    if repeat not in ("once", "daily", "weekly", "monthly"):
        raise ValueError
    result = {"repeat": repeat, "timezone": ZoneInfo(rule["timezone"]).key,
              "time": clock_time.fromisoformat(rule["time"]).strftime("%H:%M")}
    if repeat == "once":
        result["date"] = date.fromisoformat(rule["date"]).isoformat()
    if repeat in ("weekly", "monthly"):
        key, minimum, maximum = ("weekday", 0, 6) if repeat == "weekly" else ("monthday", 1, 31)
        if type(rule[key]) is not int or not minimum <= rule[key] <= maximum:
            raise ValueError
        result[key] = rule[key]
    return result


def scheduled_modes(schedule, after):
    return [(due, current) for current, rule in (
        (False, schedule["rule"]), (True, schedule.get("current_rule"))
    ) if rule and (due := next_run(rule, after)) is not None]


class Schedules:
    def __init__(self, history):
        self.history = history
        with history.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS cleanup_schedules (
                    id TEXT PRIMARY KEY, definition TEXT NOT NULL, enabled INTEGER NOT NULL, due REAL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS cleanup_scheduler (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1), paused INTEGER NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS cleanup_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, schedule_id TEXT NOT NULL,
                    requested REAL NOT NULL, all_history INTEGER NOT NULL, priority INTEGER NOT NULL DEFAULT 0, current_year INTEGER NOT NULL DEFAULT 0
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS cleanup_queue_schedule ON cleanup_queue (schedule_id)")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(cleanup_queue)")}
            if "priority" not in columns:
                db.execute("ALTER TABLE cleanup_queue ADD COLUMN priority INTEGER NOT NULL DEFAULT 0")
            if "current_year" not in columns:
                db.execute("ALTER TABLE cleanup_queue ADD COLUMN current_year INTEGER NOT NULL DEFAULT 0")
            db.execute("CREATE INDEX IF NOT EXISTS cleanup_queue_priority ON cleanup_queue (priority DESC, requested)")

    def paused(self):
        with self.history.connect() as db:
            row = db.execute("SELECT paused FROM cleanup_scheduler WHERE singleton = 1").fetchone()
        return bool(row and row["paused"])

    def set_paused(self, paused):
        with self.history.connect() as db:
            db.execute("INSERT OR REPLACE INTO cleanup_scheduler VALUES (1, ?)", (paused,))

    @staticmethod
    def decode(row):
        return {"overlap": "coalesce", **json.loads(row["definition"]), "id": row["id"],
                "enabled": bool(row["enabled"]), "due": row["due"]}

    def list(self):
        with self.history.connect() as db:
            rows = db.execute("""
                SELECT s.*, (SELECT COUNT(*) FROM cleanup_queue q WHERE q.schedule_id = s.id) AS queued
                FROM cleanup_schedules s ORDER BY due IS NULL, due, id
            """)
            return [{**self.decode(row), "queued": row["queued"]} for row in rows]

    def get(self, identifier):
        if not isinstance(identifier, str):
            raise RequestError("scheduleMissing")
        with self.history.connect() as db:
            row = db.execute("SELECT * FROM cleanup_schedules WHERE id = ?", (identifier,)).fetchone()
        if row is None:
            raise RequestError("scheduleMissing")
        return self.decode(row)

    @staticmethod
    def cleanup_scope(scope):
        if not isinstance(scope, dict):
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
            options.update(delta=scope.get("delta"), extra_states=sorted(states_to_remove(scope, operation)),
                           all_history=all_history, protected_values=scope.get("protected_values", "0"))
            previous_delta = scope.get("previous_delta", "")
            if previous_delta != "":
                value = number(previous_delta) if isinstance(previous_delta, str) else None
                if value is None or value < 0:
                    raise RequestError("invalidDelta")
                options["previous_delta"] = previous_delta
            cleanup_options(operation, options)
        return options

    def save(self, payload):
        name = payload.get("name", "")
        overlap = payload.get("overlap", "coalesce")
        if overlap not in ("skip", "coalesce", "queue"):
            raise RequestError("invalidSchedule")
        rule = payload.get("rule")
        scope = payload.get("scope")
        if not isinstance(name, str) or len(name.strip()) > 100 or not isinstance(rule, dict) or not isinstance(scope, dict):
            raise RequestError("invalidSchedule")
        options = self.cleanup_scope(scope)
        operation = options["operation"]
        identifier = payload.get("id")
        existing = self.get(identifier) if identifier else None
        if "duplicate_from" in payload:
            if identifier is not None:
                raise RequestError("invalidSchedule")
            self.get(payload["duplicate_from"])
        current_rule = payload.get("current_rule")
        if current_rule is not None and (operation != "simplify" or not isinstance(current_rule, dict)):
            raise RequestError("invalidSchedule")
        try:
            primary = clean_rule(rule)
            alternate = clean_rule({**current_rule, "timezone": primary["timezone"]}) if current_rule is not None else None
            due = min((stamp for stamp, _ in scheduled_modes({"rule": primary, "current_rule": alternate}, time.time())),
                      default=None)
        except (KeyError, TypeError, ValueError, OverflowError, ZoneInfoNotFoundError):
            raise RequestError("invalidSchedule") from None
        if due is None:
            raise RequestError("invalidScheduleTime")
        identifier = existing["id"] if existing else uuid4().hex
        enabled = existing["enabled"] if existing else True
        created = existing.get("created") if existing else time.time()
        definition = {"created": created, "name": name.strip(), "rule": primary, "current_rule": alternate, "scope": options, "overlap": overlap}
        with self.history.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if existing is None or existing["scope"]["entities"] != options["entities"]:
                taken = db.execute("""
                    SELECT 1 FROM cleanup_schedules WHERE json_extract(definition, '$.scope.entities') = ?
                """, (options["entities"],)).fetchone()
                if taken:
                    raise RequestError("scheduleEntityTaken")
            db.execute("INSERT OR REPLACE INTO cleanup_schedules VALUES (?, ?, ?, ?)",
                       (identifier, json.dumps(definition), enabled, due if enabled else None))
            db.execute("DELETE FROM cleanup_queue WHERE schedule_id = ?", (identifier,))
        return self.get(identifier)

    def enable(self, schedule, enabled):
        due = min((stamp for stamp, _ in scheduled_modes(schedule, time.time())), default=None) if enabled else None
        if enabled and due is None:
            raise RequestError("invalidScheduleTime")
        with self.history.connect() as db:
            db.execute("UPDATE cleanup_schedules SET enabled = ?, due = ? WHERE id = ?",
                       (enabled, due, schedule["id"]))
            if not enabled:
                db.execute("DELETE FROM cleanup_queue WHERE schedule_id = ?", (schedule["id"],))

    def delete(self, schedule):
        with self.history.connect() as db:
            db.execute("DELETE FROM cleanup_queue WHERE schedule_id = ?", (schedule["id"],))
            db.execute("DELETE FROM cleanup_schedules WHERE id = ?", (schedule["id"],))

    def clear(self, schedule):
        with self.history.connect() as db:
            db.execute("DELETE FROM cleanup_queue WHERE schedule_id = ?", (schedule["id"],))

    @staticmethod
    def enqueue(db, schedule, requested, active_id, all_history=False, current_year=False, active_current=False):
        identifier = schedule["id"]
        policy = schedule["overlap"]
        if policy != "queue":
            pending = db.execute("SELECT 1 FROM cleanup_queue WHERE schedule_id = ? AND current_year = ? LIMIT 1",
                                 (identifier, current_year)).fetchone()
            if pending or (policy == "skip" and identifier == active_id and current_year == active_current):
                return None
        cursor = db.execute("INSERT INTO cleanup_queue (schedule_id, requested, all_history, current_year) VALUES (?, ?, ?, ?)",
                            (identifier, requested, all_history, current_year))
        return cursor.lastrowid

    def request(self, schedule, active_id, all_history, current_year=False, active_current=False):
        with self.history.connect() as db:
            return self.enqueue(db, schedule, time.time(), active_id, all_history, current_year, active_current)

    def collect_due(self, now, active_id, active_current=False):
        with self.history.connect() as db:
            for _ in range(100):
                row = db.execute("""
                    SELECT * FROM cleanup_schedules WHERE enabled = 1 AND due <= ?
                    ORDER BY due, id LIMIT 1
                """, (now,)).fetchone()
                if row is None:
                    break
                schedule = self.decode(row)
                due_at = schedule["due"]
                if schedule.get("current_rule"):
                    modes = [current for due, current in scheduled_modes(schedule, due_at - .001) if due == due_at]
                else:
                    modes = [False]
                for current in modes:
                    self.enqueue(db, schedule, due_at, active_id, current_year=current, active_current=active_current)
                after = due_at if schedule["overlap"] == "queue" or schedule.get("current_rule") else now
                due = min((stamp for stamp, _ in scheduled_modes(schedule, after)), default=None)
                db.execute("UPDATE cleanup_schedules SET enabled = ?, due = ? WHERE id = ?",
                           (due is not None, due, schedule["id"]))

    def queue_rows(self, limit=-1):
        with self.history.connect() as db:
            return db.execute("""
                SELECT s.*, q.id AS queue_id, q.all_history, q.current_year, q.priority, q.requested
                FROM cleanup_queue q JOIN cleanup_schedules s ON s.id = q.schedule_id
                ORDER BY q.priority DESC, q.requested, q.id LIMIT ?
            """, (limit,)).fetchall()

    def queue(self):
        return [{"id": row["queue_id"], "schedule_id": row["id"], "requested": row["requested"],
                 "priority": bool(row["priority"]), "all_history": bool(row["all_history"]), "current_year": bool(row["current_year"])}
                for row in self.queue_rows()]

    def queued_by_entity(self):
        with self.history.connect() as db:
            rows = db.execute("""
                SELECT json_extract(s.definition, '$.scope.entities') AS entity, COUNT(*) AS count
                FROM cleanup_queue q JOIN cleanup_schedules s ON s.id = q.schedule_id
                GROUP BY entity
            """)
            return {row["entity"]: row["count"] for row in rows}

    def update_queue(self, identifier, action):
        if type(identifier) is not int or identifier <= 0 or identifier > 2**53 - 1:
            raise RequestError("scheduleQueueMissing")
        with self.history.connect() as db:
            if action == "queue_remove":
                changed = db.execute("DELETE FROM cleanup_queue WHERE id = ?", (identifier,))
            else:
                changed = db.execute("UPDATE cleanup_queue SET priority = ? WHERE id = ?",
                                     (action == "queue_prioritize", identifier))
            if not changed.rowcount:
                raise RequestError("scheduleQueueMissing")

    def head(self):
        rows = self.queue_rows(limit=1)
        if rows:
            row = rows[0]
            return self.decode(row), row["queue_id"], bool(row["all_history"]), bool(row["current_year"])
        return None
