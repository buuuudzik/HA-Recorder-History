"""Queries and transactional maintenance for the Recorder schema."""

import hashlib
import hmac
import json
import re
import struct
from contextlib import nullcontext
from decimal import Decimal, InvalidOperation, localcontext
from tempfile import SpooledTemporaryFile

from database import RequestError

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
ENTITY_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")


def parse_scope(data):
    entities = data.get("entities", "")
    if not isinstance(entities, str):
        raise RequestError("Podaj identyfikatory encji jako tekst.")
    entities = sorted(set(re.split(r"[\s,]+", entities.strip()))) if entities.strip() else []
    if len(entities) > 500 or any(not ENTITY_ID.fullmatch(item) for item in entities):
        raise RequestError("Podaj maksymalnie 500 poprawnych identyfikatorów, np. sensor.temperature.")
    conditions, params = [], []
    start, end = data.get("start"), data.get("end")
    for value, op in ((start, ">="), (end, "<")):
        if value is not None:
            if type(value) not in (float, int) or not -62135596800 <= value <= 253402300799:
                raise RequestError("Niepoprawna data.")
            conditions.append(f"s.last_updated_ts {op} ?")
            params.append(value)
    if start is not None and end is not None and start >= end:
        raise RequestError("Koniec okresu musi wypadać po początku.")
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


def number(value):
    if value is None or len(value) > 255:
        return None
    try:
        result = Decimal(value)
    except InvalidOperation:
        return None
    return result if result.is_finite() and (not result or abs(result.adjusted()) <= 300) else None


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


def scan(db, operation, data, conditions, params, entities, secret, backend, candidates):
    delta, target = None, None
    if operation == "simplify":
        raw = data.get("delta")
        delta = number(raw) if isinstance(raw, str) else None
        if delta is None or delta < 0:
            raise RequestError("Delta musi być skończoną liczbą nieujemną.")
    elif operation == "remove":
        target = data.get("state")
        if not isinstance(target, str) or not 1 <= len(target) <= 255:
            raise RequestError("Podaj dokładny stan o długości od 1 do 255 znaków.")
    else:
        raise RequestError("Nieznana operacja.")
    if not entities:
        raise RequestError("Wybierz co najmniej jedną encję do analizy lub usuwania.")
    state_bytes = STATE_BYTES.format(byte_cast=backend.byte_cast)
    digest = hmac.new(secret, digestmod=hashlib.sha256)
    digest.update(json.dumps([backend.identity(), operation, entities, conditions, params,
                              str(delta), target]).encode())
    counts = []
    sample = []
    # Scope is explicit. A per-entity cursor keeps full-history analysis streaming.
    where = "WHERE " + " AND ".join(["m.entity_id = ?", *conditions])
    for entity in entities:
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
            anchor = None
            row = next(rows, None)
            while row is not None:
                following = next(rows, None)
                total += 1
                candidate = False
                if row["id"] not in protected:
                    if operation == "remove":
                        candidate = row["state"] == target
                    elif following is not None and anchor is not None:
                        candidate = equivalent(row, anchor, delta)
                if candidate:
                    count += 1
                    estimated += row["bytes"]
                    if candidates is not None:
                        candidates.write(struct.pack(">Q", row["id"]))
                    digest.update(json.dumps([entity, row["id"], row["ts"], row["state"],
                                              row["attrs"]], separators=(",", ":")).encode())
                    if len(sample) < 15:
                        sample.append({"entity": entity, "state": row["state"], "ts": row["ts"]})
                else:
                    anchor = row
                row = following
        counts.append({"entity": entity, "entries": total, "candidates": count, "bytes": estimated})
    total = sum(row["entries"] for row in counts)
    count = sum(row["candidates"] for row in counts)
    return {"entries": total, "candidates": count, "percent": 100 * count / total if total else 0,
            "bytes": sum(row["bytes"] for row in counts), "entities": counts, "sample": sample,
            "token": digest.hexdigest()}


def delete_candidates(db, candidates):
    candidates.seek(0)
    deleted = 0
    while batch := candidates.read(8 * 500):
        ids = [row[0] for row in struct.iter_unpack(">Q", batch)]
        placeholders = ",".join("?" for _ in ids)
        db.execute(f"UPDATE states SET old_state_id = NULL WHERE old_state_id IN ({placeholders})", ids)
        _, count = db.execute(f"DELETE FROM states WHERE state_id IN ({placeholders})", ids)
        deleted += count
    return deleted


def run(backend, data, secret, cleanup_enabled):
    conditions, params, entities = parse_scope(data)
    operation = data.get("operation")
    apply = "token" in data
    if apply and (not cleanup_enabled or operation not in ("simplify", "remove")):
        raise RequestError("Czyszczenie jest wyłączone lub operacja nie obsługuje zapisu.")
    spool = SpooledTemporaryFile(max_size=1024 * 1024) if apply else nullcontext()
    with spool as candidates, backend.transaction(write=apply) as db:
        if operation == "report":
            return report(db, conditions, params, entities, backend.byte_cast)
        result = scan(db, operation, data, conditions, params, entities, secret, backend, candidates)
        if apply:
            token = data["token"]
            if not isinstance(token, str) or not hmac.compare_digest(
                token.encode(), result["token"].encode()
            ):
                raise RequestError("Wynik się zmienił. Wygeneruj nowy podgląd.")
            deleted = delete_candidates(db, candidates)
            if deleted != result["candidates"]:
                raise RequestError("Wynik się zmienił. Wygeneruj nowy podgląd.")
            return {"deleted": deleted}
        return result
