"""Queries and transactional maintenance for the Recorder schema."""

import gzip
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from collections import deque
from contextlib import nullcontext
from decimal import Decimal, InvalidOperation, localcontext
from functools import lru_cache
from itertools import islice
from tempfile import TemporaryFile

from database import DatabaseConnectionLost, DatabaseError, RequestError
from ha_recorder import queue_purge

FROM_STATES = """
    FROM states s
    JOIN states_meta m USING (metadata_id)
    LEFT JOIN state_attributes a USING (attributes_id)
"""
STATE_BYTES = """32 + COALESCE(length(CAST(s.state AS {byte_cast})), 0)
    + COALESCE(length(s.context_id_bin), 0) + COALESCE(length(s.context_user_id_bin), 0)
    + COALESCE(length(s.context_parent_id_bin), 0)
    + COALESCE(length(CAST(s.attributes AS {byte_cast})), 0)"""
ATTR_BYTES = "COALESCE(length(CAST(a.shared_attrs AS {byte_cast})), 0)"
OPERATIONS = ("report", "simplify", "remove", "purge")
ENTITY_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
NUMERIC_STATE = re.compile(r"[-+]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?")
ENTITY_PATTERN = re.compile(r"[a-z0-9_.*?]+")
MAX_ENTITIES = 500
PREVIEW_LIMIT = 100
LIVE_PREVIEW_MINIMUM = 10
DELETE_BATCH_SIZE = 100
DELETE_TRANSACTION_SIZE = 2000
PREVIEW_TTL = 7200


class CleanupPreviews:
    """Own the latest cleanup plan for the server's single worker."""

    def __init__(self, directory=None):
        self.directory = directory
        self.plan = None

    def close(self):
        if self.plan:
            self.plan[4].close()
            self.plan = None

    def save(self, scope, count, records):
        token = secrets.token_urlsafe()
        records.seek(0)
        self.plan = token, scope, time.monotonic() + PREVIEW_TTL, count, records
        return token

    def expire(self):
        if self.plan and self.plan[2] < time.monotonic():
            self.close()

    def take(self, token, scope):
        self.expire()
        if not self.plan or not isinstance(token, str) or not hmac.compare_digest(
            token.encode(), self.plan[0].encode()
        ) or scope != self.plan[1]:
            raise RequestError("cleanupPreviewExpired")
        _, _, _, count, records = self.plan
        self.plan = None
        return records, count


def split_entity_ids(value):
    value = value.strip()
    return set(re.split(r"[\s,]+", value)) if value else set()


def expand_entities(backend, value):
    if not isinstance(value, str):
        raise RequestError("invalidEntityInput")
    terms = split_entity_ids(value)
    if len(terms) > MAX_ENTITIES:
        raise RequestError("tooManyExpandedEntities")
    entities = set()
    patterns = []
    for term in sorted(terms):
        if ENTITY_ID.fullmatch(term):
            entities.add(term)
        elif ENTITY_PATTERN.fullmatch(term) and ("*" in term or "?" in term):
            patterns.append(term.replace("_", "!_").replace("*", "%").replace("?", "_"))
        else:
            raise RequestError("invalidEntityPattern")
    if not patterns:
        raise RequestError("entityPatternRequired")
    conditions = " OR ".join("entity_id LIKE ? ESCAPE '!'" for _ in patterns)
    with backend.transaction(write=False) as db:
        rows, _ = db.execute(f"""
            SELECT entity_id FROM states_meta WHERE {conditions} LIMIT ?
        """, [*patterns, MAX_ENTITIES + 1])
    if not rows:
        raise RequestError("entityPatternNoMatches")
    entities.update(row["entity_id"] for row in rows)
    if len(entities) > MAX_ENTITIES:
        raise RequestError("tooManyExpandedEntities")
    return sorted(entities)


def parse_scope(data):
    entities = data.get("entities", "")
    if not isinstance(entities, str):
        raise RequestError("invalidEntityInput")
    entities = sorted(split_entity_ids(entities))
    if len(entities) > MAX_ENTITIES or any(not ENTITY_ID.fullmatch(item) for item in entities):
        raise RequestError("invalidEntities")
    conditions, params = [], []
    start, end = data.get("start"), data.get("end")
    for value, op in ((start, ">="), (end, "<")):
        if value is not None:
            if type(value) not in (float, int) or not -62135596800 <= value <= 253402300799:
                raise RequestError("invalidDate")
            conditions.append(f"s.last_updated_ts {op} ?")
            params.append(value)
    if start is not None and end is not None and start >= end:
        raise RequestError("invalidRange")
    return conditions, params, entities


def report(db, conditions, params, entities, byte_cast):
    state_bytes = STATE_BYTES.format(byte_cast=byte_cast)
    attr_bytes = ATTR_BYTES.format(byte_cast=byte_cast)
    if entities:
        conditions = [*conditions, f"m.entity_id IN ({','.join('?' for _ in entities)})"]
        params = [*params, *entities]
    where = "WHERE " + " AND ".join(conditions) if conditions else ""
    result, _ = db.execute(f"""
        SELECT m.entity_id AS entity, COUNT(*) AS entries,
            SUM({state_bytes} + {attr_bytes}) AS logical_bytes,
            SUM({attr_bytes}) AS shared_reference_bytes
        {FROM_STATES} {where} GROUP BY m.metadata_id, m.entity_id ORDER BY logical_bytes DESC, entity
    """, params)
    rows = [dict(row) for row in result]
    for row in rows:
        row["logical_bytes"] = int(row["logical_bytes"])
    referenced = sum(int(row.pop("shared_reference_bytes")) for row in rows)
    present = {row["entity"] for row in rows}
    rows.extend({"entity": entity, "entries": 0, "logical_bytes": 0}
                for entity in entities if entity not in present)
    shared, _ = db.execute(f"""
        SELECT COALESCE(SUM(bytes), 0) AS shared_bytes FROM (
            SELECT DISTINCT a.attributes_id, {attr_bytes} AS bytes {FROM_STATES} {where}
        ) AS shared_attributes
    """, params)
    return {"entities": rows, "entries": sum(row["entries"] for row in rows),
            "logical_bytes": sum(row["logical_bytes"] for row in rows), "shared_bytes": int(shared[0]["shared_bytes"]),
            "shared_reference_bytes": referenced}


def measure_entity(db, entity, byte_cast, control, batch_size=10_000):
    metadata, _ = db.execute("SELECT metadata_id FROM states_meta WHERE entity_id = ?", (entity,))
    result = dict(entries=0, logical_bytes=0, stored_bytes=0)
    if not metadata:
        return result

    metadata_id = metadata[0]["metadata_id"]
    state_bytes = STATE_BYTES.format(byte_cast=byte_cast)
    attr_bytes = ATTR_BYTES.format(byte_cast=byte_cast)
    seen_attributes = set()
    batch = 0
    # The Recorder index orders each entity by timestamp, with the primary
    # key breaking ties. Scan legacy NULL timestamps as a separate range.
    for timestamp_range in ("IS NULL", "IS NOT NULL"):
        last = None
        while True:
            control.check()
            after = ""
            params = [metadata_id]
            if last is not None:
                if last["last_updated_ts"] is None:
                    after = "AND s.state_id > ?"
                    params.append(last["state_id"])
                else:
                    timestamp = last["last_updated_ts"]
                    after = "AND s.last_updated_ts >= ? AND (s.last_updated_ts > ? OR s.state_id > ?)"
                    params.extend((timestamp, timestamp, last["state_id"]))
            batch += 1
            control.update_measurement("inventoryWaitingForBatch", batch=batch, entries=result["entries"],
                                       stored_bytes=result["stored_bytes"])
            rows, _ = db.execute(f"""
                SELECT batch.state_id, batch.last_updated_ts, batch.state_bytes,
                       a.attributes_id, {attr_bytes} AS attr_bytes
                FROM (
                    SELECT s.state_id, s.last_updated_ts, s.attributes_id, {state_bytes} AS state_bytes
                    FROM states s
                    WHERE s.metadata_id = ? AND s.last_updated_ts {timestamp_range} {after}
                    ORDER BY s.last_updated_ts, s.state_id
                    LIMIT ?
                ) AS batch
                LEFT JOIN state_attributes a ON a.attributes_id = batch.attributes_id
                ORDER BY batch.last_updated_ts, batch.state_id
            """, [*params, batch_size])
            for row in rows:
                state_size, attr_size = row["state_bytes"], row["attr_bytes"]
                result["logical_bytes"] += state_size + attr_size
                result["stored_bytes"] += state_size
                attr_id = row["attributes_id"]
                if attr_id is not None and attr_id not in seen_attributes:
                    seen_attributes.add(attr_id)
                    result["stored_bytes"] += attr_size
            result["entries"] += len(rows)
            if len(rows) < batch_size:
                break
            last = rows[-1]
    control.update_measurement("inventoryFinishingMeasurement", entries=result["entries"],
                               stored_bytes=result["stored_bytes"])
    return result


def number(value):
    if value is None or len(value) > 255:
        return None
    try:
        result = Decimal(value)
    except InvalidOperation:
        return None
    return result if result.is_finite() and (not result or abs(result.adjusted()) <= 300) else None


def entity_extrema(backend, entity, start, end):
    if not isinstance(entity, str) or not ENTITY_ID.fullmatch(entity):
        raise RequestError("invalidEntities")
    if (not all(isinstance(value, (float, int)) and 0 <= value <= 253402300799 for value in (start, end))
            or not 0 < end - start <= 26 * 3600):
        raise RequestError("invalidRange")
    minimum = maximum = None
    with backend.transaction(write=False) as db:
        with db.stream("""
            SELECT s.state FROM states_meta m JOIN states s USING (metadata_id)
            WHERE m.entity_id = ? AND s.last_updated_ts >= ? AND s.last_updated_ts < ?
        """, (entity, start, end)) as rows:
            for row in rows:
                value = number(row["state"])
                if value is not None:
                    if minimum is None or value < minimum:
                        minimum = value
                    if maximum is None or value > maximum:
                        maximum = value
    return {"min": str(minimum) if minimum is not None else None,
            "max": str(maximum) if maximum is not None else None}


def equivalent(row, anchor, delta):
    if row["attrs"] != anchor["attrs"] or row["state"] is None or anchor["state"] is None:
        return False
    if row["state"] == anchor["state"]:
        return True
    current, previous = number(row["state"]), number(anchor["state"])
    if current is None or previous is None:
        return False
    with localcontext() as context:
        # Cover the supported exponent range and all digits of either value.
        context.prec = 860
        return abs(current - previous) <= delta


def scan_row_data(entity, row):
    return json.dumps([entity, row["id"], row["ts"], row["state"], row["attrs"]],
                      separators=(",", ":")).encode()


def row_fingerprint(entity, row):
    return hashlib.sha256(scan_row_data(entity, row)).hexdigest()


def protected_states(data):
    raw = data.get("protected_values", "0")
    if not isinstance(raw, str) or len(raw) > 2000:
        raise RequestError("invalidProtectedValues")
    values = {part.strip() for part in re.split(r"[,;\n]", raw) if part.strip()}
    if len(values) > 50 or any(len(value) > 255 for value in values):
        raise RequestError("invalidProtectedValues")
    numeric = set()
    text = set()
    for value in values:
        parsed = number(value)
        (text if parsed is None else numeric).add(value if parsed is None else parsed)
    return numeric, text


def states_to_remove(data, operation):
    key, legacy = ("extra_states", "extra_state") if operation == "simplify" else ("states", "state")
    values = data.get(key)
    if key not in data:
        value = data.get(legacy, "")
        values = [] if value == "" else [value]
    if (not isinstance(values, list) or len(values) > 50
            or any(not isinstance(value, str) or not 1 <= len(value) <= 255 for value in values)
            or (operation == "remove" and not values)):
        raise RequestError("invalidStateList")
    return set(values)


def cleanup_options(operation, data):
    sample_size = data.get("sample_size", PREVIEW_LIMIT)
    if type(sample_size) is not int or not 1 <= sample_size <= 1000:
        raise RequestError("invalidSampleSize")
    targets = states_to_remove(data, operation)
    if operation == "simplify":
        raw = data.get("delta")
        delta = number(raw) if isinstance(raw, str) else None
        if delta is None or delta < 0:
            raise RequestError("invalidDelta")
        return delta, targets, sample_size, protected_states(data)
    return None, targets, sample_size, (set(), set())


def scan(db, operation, data, conditions, params, entities, backend, candidates, control):
    delta, targets, sample_size, (protected_numbers, protected_text) = cleanup_options(operation, data)
    previous_delta = data.get("previous_delta")
    year_start = data.get("year_start")
    if previous_delta is not None:
        previous_delta = number(previous_delta) if isinstance(previous_delta, str) else None
        if previous_delta is None or previous_delta < 0 or type(year_start) not in (float, int) or not 0 < year_start < 253402300799:
            raise RequestError("invalidDelta")

    def period(row):
        if previous_delta is None:
            return 1
        if row["ts"] is None:
            return 0
        return 1 if row["ts"] < year_start else 2

    @lru_cache(maxsize=1024)
    def protected_state(value):
        return value in protected_text or (bool(protected_numbers) and number(value) in protected_numbers)
    if not entities:
        raise RequestError("entitiesRequired")
    state_bytes = STATE_BYTES.format(byte_cast=backend.byte_cast)
    counts = []
    sample = []
    context = deque(maxlen=min(25, sample_size - 1))
    unusual = {}
    sample_has_candidate = False
    # Scope is explicit. A per-entity cursor keeps full-history analysis streaming.
    where = "WHERE " + " AND ".join(["m.entity_id = ?", *conditions])
    completed_entries = completed_candidates = completed_bytes = 0
    for entity in entities:
        if control:
            control.check()
            control.analysis_progress = {
                "entity": entity, "entries": completed_entries,
                "candidates": completed_candidates, "bytes": completed_bytes,
            }
        latest, _ = db.execute("""
            SELECT s.state_id AS id FROM states s JOIN states_meta m USING (metadata_id)
            WHERE m.entity_id = ? ORDER BY s.state_id DESC LIMIT 2
        """, (entity,))
        protected = {row["id"] for row in latest}
        with db.stream(f"""
            SELECT s.state_id AS id, s.state, s.last_updated_ts AS ts,
                COALESCE(a.shared_attrs, s.attributes, '{{}}') AS attrs,
                ({state_bytes}) AS bytes
            {FROM_STATES} {where}
            ORDER BY s.last_updated_ts, s.state_id
        """, [entity, *params]) as cursor:
            rows = iter(cursor)
            total = count = estimated = 0
            next_update = time.monotonic() + 0.5
            anchor = previous = None
            row = next(rows, None)
            while row is not None:
                if control:
                    control.check()
                following = next(rows, None)
                total += 1
                row_period = period(row)
                if previous is not None and period(previous) != row_period:
                    anchor = previous = None
                has_following = following is not None and period(following) == row_period
                candidate = False
                state_match = row["state"] in targets
                if operation == "simplify" and row["state"] is not None:
                    state = row["state"]
                    if state in unusual:
                        unusual[state] += 1
                    elif len(unusual) < 30 and not NUMERIC_STATE.fullmatch(state.strip()):
                        unusual[state] = 1
                keep_value = operation == "simplify" and protected_state(row["state"])
                if keep_value:
                    state_match = False
                if row["id"] not in protected:
                    if keep_value:
                        candidate = has_following and previous is not None and equivalent(row, previous, 0)
                    elif state_match or operation == "remove":
                        candidate = state_match
                    elif has_following and anchor is not None and row_period:
                        effective_delta = previous_delta if previous_delta is not None and row_period == 1 else delta
                        candidate = equivalent(row, anchor, effective_delta)
                if candidate:
                    count += 1
                    estimated += row["bytes"]
                    if candidates is not None:
                        witnesses = [(state_id, None) for state_id in protected]
                        relevant = (row, anchor, following) if operation == "simplify" and not state_match else (row,)
                        witnesses.extend((item["id"], row_fingerprint(entity, item)) for item in relevant)
                        candidates.write(json.dumps([row["id"], witnesses], separators=(",", ":")).encode() + b"\n")
                else:
                    anchor = row
                if candidate and not sample_has_candidate:
                    if len(sample) == sample_size:
                        sample = list(context)
                    sample_has_candidate = True
                if len(sample) < sample_size or not sample_has_candidate:
                    entry = {"entity": entity, "state": row["state"], "ts": row["ts"],
                             "candidate": candidate, "reason": "state" if state_match and candidate else "duplicate"}
                    if len(sample) < sample_size:
                        sample.append(entry)
                    if not sample_has_candidate:
                        context.append(entry)
                if control:
                    publish_sample = (operation == "simplify" and sample_has_candidate
                                      and len(sample) >= min(LIVE_PREVIEW_MINIMUM, sample_size))
                    now = time.monotonic()
                    published_size = len(control.analysis_sample or ())
                    sample_ready = publish_sample and published_size == 0
                    sample_complete = publish_sample and published_size < len(sample) == sample_size
                    if now >= next_update or sample_ready or sample_complete:
                        control.analysis_progress = {
                            "entity": entity, "entries": completed_entries + total,
                            "candidates": completed_candidates + count, "bytes": completed_bytes + estimated,
                        }
                        if publish_sample and len(sample) != published_size:
                            control.analysis_sample = sample.copy()
                        next_update = now + 0.5
                previous, row = row, following
        completed_entries += total
        completed_candidates += count
        completed_bytes += estimated
        if control:
            control.analysis_progress = {
                "entity": entity, "entries": completed_entries,
                "candidates": completed_candidates, "bytes": completed_bytes,
            }
            if control.analysis_sample is not None:
                control.analysis_sample = sample.copy()
        counts.append({"entity": entity, "entries": total, "candidates": count, "bytes": estimated})
    return {"entries": completed_entries, "candidates": completed_candidates,
            "percent": 100 * completed_candidates / completed_entries if completed_entries else 0,
            "bytes": completed_bytes, "entities": counts, "sample": sample, "unusual_states": unusual}


def delete_candidates(db, candidates, control, backend):
    deleted = 0
    select_hint = "STRAIGHT_JOIN" if backend.name == "MariaDB" else ""
    lock = "FOR UPDATE" if backend.name == "MariaDB" else ""
    while batch := list(islice(candidates, DELETE_BATCH_SIZE)):
        if control:
            control.check()
        ids = []
        witnesses = {}
        for record in batch:
            state_id, expected = json.loads(record)
            ids.append(state_id)
            for witness_id, fingerprint in expected:
                if fingerprint is not None or witness_id not in witnesses:
                    witnesses[witness_id] = fingerprint
        if witnesses:
            # MariaDB validates the snapshot against current rows before taking any writes.
            marks = ",".join("?" for _ in witnesses)
            rows, _ = db.execute(f"""
                SELECT {select_hint} s.state_id AS id, m.entity_id AS entity, s.state, s.last_updated_ts AS ts,
                       COALESCE(a.shared_attrs, s.attributes, '{{}}') AS attrs
                {FROM_STATES}
                WHERE s.state_id IN ({marks})
                {lock}
            """, tuple(witnesses))
            if len(rows) != len(witnesses) or any(
                witnesses[row["id"]] is not None
                and row_fingerprint(row["entity"], row) != witnesses[row["id"]]
                for row in rows
            ):
                raise RequestError("stalePreview")
        placeholders = ",".join("?" for _ in ids)
        db.execute(f"UPDATE states SET old_state_id = NULL WHERE old_state_id IN ({placeholders})", ids)
        _, count = db.execute(f"DELETE FROM states WHERE state_id IN ({placeholders})", ids)
        if count != len(ids):
            raise RequestError("stalePreview")
        deleted += count
    return deleted


def apply_cleanup(backend, records, total, control):
    from jobs import JobCancelled

    deleted = 0
    try:
        with control.phase("queryDelete") if control else nullcontext():
            if not total and control:
                control.finish()
            while deleted < total:
                size = min(DELETE_TRANSACTION_SIZE, total - deleted) if backend.name == "MariaDB" else total
                if control:
                    control.cleanup_progress = {"deleted": deleted, "total": total, "batch": size}
                with backend.transaction(write=True, control=control, finalize=deleted + size == total) as db:
                    if delete_candidates(db, islice(records, size), control, backend) != size:
                        raise RequestError("stalePreview")
                deleted += size
                if control:
                    control.cleanup_progress = {"deleted": deleted, "total": total, "batch": 0}
                    if deleted % 10_000 == 0 or deleted == total:
                        logging.info("Job %s: committed cleanup of %s/%s rows", control.id, deleted, total)
    except (RequestError, DatabaseError, JobCancelled, OSError, EOFError) as exc:
        if control and control.cleanup_progress is not None:
            control.cleanup_progress = {"deleted": deleted, "total": total, "batch": 0}
        if not deleted and not isinstance(exc, DatabaseConnectionLost):
            if isinstance(exc, (OSError, EOFError)):
                raise RequestError("cleanupPlanStorage") from exc
            raise
        key = ("jobCancelled" if isinstance(exc, JobCancelled) else
               "databaseError" if isinstance(exc, DatabaseError) else
               "cleanupPlanStorage" if isinstance(exc, (OSError, EOFError)) else str(exc))
        return {"deleted": deleted, "total": total, "cleanup_error": key,
                "detail": str(exc) if isinstance(exc, DatabaseError) else None,
                "commit_unknown": isinstance(exc, DatabaseConnectionLost)}
    return {"deleted": deleted}


def purge_entity(backend, entity, data, secret, control):
    days = data.get("keep_days")
    if type(days) is not int or not 0 <= days <= 365000:
        raise RequestError("invalidKeepDays")

    now = int(time.time())

    def signature(issued):
        scope = [backend.identity(), "purge", entity, days, issued]
        return hmac.new(secret, json.dumps(scope).encode(), hashlib.sha256).hexdigest()

    if "token" in data or data.get("direct") is True:
        token = data.get("token")
        issued, _, digest = token.partition(".") if isinstance(token, str) else ("", "", "")
        if "token" in data and (not re.fullmatch(r"[0-9]{1,12}", issued)
                or not 0 <= now - int(issued) <= 900
                or not hmac.compare_digest(digest.encode(), signature(int(issued)).encode())):
            raise RequestError("stalePreview")
        if control:
            control.finish()
        with control.phase("queuePurge") if control else nullcontext():
            queue_purge(entity, days)
        return {"queued": True}

    cutoff = now - days * 86400
    state_bytes = STATE_BYTES.format(byte_cast=backend.byte_cast)
    with backend.transaction(write=False, control=control) as db:
        with control.phase("queryScan") if control else nullcontext():
            rows, _ = db.execute(f"""
                SELECT COUNT(*) AS entries,
                    SUM(CASE WHEN s.last_updated_ts < ? THEN 1 ELSE 0 END) AS candidates,
                    SUM(CASE WHEN s.last_updated_ts < ? THEN {state_bytes} ELSE 0 END) AS bytes
                FROM states s JOIN states_meta m USING (metadata_id)
                WHERE m.entity_id = ?
            """, (cutoff, cutoff, entity))
    row = rows[0]
    entries, candidates = row["entries"], int(row["candidates"] or 0)
    count = {"entity": entity, "entries": entries, "candidates": candidates, "bytes": int(row["bytes"] or 0)}
    return {**count, "percent": 100 * candidates / entries if entries else 0,
            "entities": [count], "sample": [], "token": f"{now}.{signature(now)}"}


def run(backend, data, secret, cleanup_enabled, control=None, previews=None):
    conditions, params, entities = parse_scope(data)
    operation = data.get("operation")
    apply = "token" in data
    direct = data.get("direct") is True
    if apply and direct:
        raise RequestError("invalidOperation")
    if (apply or direct) and (not cleanup_enabled or operation not in ("simplify", "remove", "purge")):
        raise RequestError("cleanupForbidden")
    if operation == "purge":
        if len(entities) != 1:
            raise RequestError("purgeOneEntity")
        if conditions:
            raise RequestError("purgeNoDates")
        return purge_entity(backend, entities[0], data, secret, control)
    if operation == "report":
        with backend.transaction(write=False, control=control) as db:
            with control.phase("queryReport") if control else nullcontext():
                return report(db, conditions, params, entities, backend.byte_cast)
    if operation not in ("simplify", "remove"):
        raise RequestError("invalidOperation")
    if operation == "simplify" and data.get("current_year") is True:
        year_start, year_end = data.get("year_start"), data.get("year_end")
        if (type(year_start) not in (int, float) or type(year_end) not in (int, float)
                or not 0 < year_start < year_end <= 253402300799):
            raise RequestError("invalidRange")
        conditions.extend(("s.last_updated_ts >= ?", "s.last_updated_ts < ?"))
        params.extend((year_start, year_end))
    scope = (backend.identity(), operation, entities, conditions, params, data.get("delta"),
             tuple(sorted(states_to_remove(data, operation))), data.get("protected_values", "0"),
             data.get("previous_delta"), data.get("year_start"))
    if apply:
        if previews is None:
            raise RequestError("cleanupPreviewExpired")
        records, count = previews.take(data["token"], scope)
        with records, gzip.GzipFile(fileobj=records, mode="rb") as plan:
            return apply_cleanup(backend, plan, count, control)

    records = None
    if cleanup_enabled and previews is not None and not direct:
        previews.close()
    try:
        if direct or (cleanup_enabled and previews is not None):
            records = TemporaryFile(dir=previews.directory if previews else None)
        with backend.transaction(write=False, control=control, finalize=not direct) as db:
            with control.phase("queryScan") if control else nullcontext():
                plan = gzip.GzipFile(fileobj=records, mode="wb", compresslevel=1) if records else nullcontext()
                with plan as writer:
                    result = scan(db, operation, data, conditions, params, entities, backend, writer, control)
        if direct:
            records.seek(0)
            with gzip.GzipFile(fileobj=records, mode="rb") as plan:
                return apply_cleanup(backend, plan, result["candidates"], control)
        if records is not None and result["candidates"]:
            result["token"] = previews.save(scope, result["candidates"], records)
            records = None
        return result
    except OSError as exc:
        raise RequestError("cleanupPlanStorage") from exc
    finally:
        if records is not None:
            records.close()
