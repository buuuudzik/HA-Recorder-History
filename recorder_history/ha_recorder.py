"""Delegate entity purges to Recorder so it can update its caches."""

import json
import math
import os
from urllib.error import URLError
from urllib.request import Request, urlopen

from database import RequestError


CORE_API = "http://supervisor/core/api"


def recorder_action(action, payload):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RequestError("purgeUnavailable")
    request = Request(
        f"{CORE_API}/services/recorder/{action}",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=10):
            pass
    except (URLError, TimeoutError, OSError):
        raise RequestError("purgeRequestFailed") from None


def queue_purge(entity, keep_days):
    # An exact glob avoids expanding group.* into members on older Home Assistant releases.
    recorder_action("purge_entities", {"entity_globs": [entity], "keep_days": keep_days})


def queue_repack(keep_days):
    recorder_action("purge", {"repack": True, "apply_filter": False, "keep_days": keep_days})


def read_entity_state(entity):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise OSError("Supervisor token is unavailable")
    request = Request(f"{CORE_API}/states/{entity}", headers={"Authorization": f"Bearer {token}"})
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def get_entity_directory():
    """Return display names and numeric-state hints without exposing live values."""
    directory = {"names": {}, "numeric": {}}
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return directory
    request = Request(f"{CORE_API}/states", headers={"Authorization": f"Bearer {token}"})
    try:
        with urlopen(request, timeout=8) as response:
            states = json.load(response)
    except (OSError, ValueError):
        return directory
    if not isinstance(states, list):
        return directory
    for state in states:
        if not isinstance(state, dict):
            continue
        entity_id = state.get("entity_id")
        if not isinstance(entity_id, str):
            continue
        attributes = state.get("attributes")
        if isinstance(attributes, dict):
            name = attributes.get("friendly_name")
            if isinstance(name, str) and name.strip() and name.strip() != entity_id:
                directory["names"][entity_id] = name.strip()
            if attributes.get("state_class") in ("measurement", "total", "total_increasing"):
                directory["numeric"][entity_id] = True
                continue
        value = state.get("state")
        if isinstance(value, str) and value not in ("unknown", "unavailable", ""):
            try:
                directory["numeric"][entity_id] = math.isfinite(float(value))
            except ValueError:
                directory["numeric"][entity_id] = False
    return directory
