"""Delegate entity purges to Recorder so it can update its caches."""

import json
import os
from urllib.error import URLError
from urllib.request import Request, urlopen

from database import RequestError


def queue_purge(entity, keep_days):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RequestError("purgeUnavailable")
    # An exact glob avoids expanding group.* into members on older Home Assistant releases.
    request = Request(
        "http://supervisor/core/api/services/recorder/purge_entities",
        data=json.dumps({"entity_globs": [entity], "keep_days": keep_days}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=10):
            pass
    except (URLError, TimeoutError, OSError):
        raise RequestError("purgeRequestFailed") from None


def get_entity_names():
    """Return only the display names and IDs from Home Assistant's current states."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return {}
    request = Request("http://supervisor/core/api/states",
                      headers={"Authorization": f"Bearer {token}"})
    try:
        with urlopen(request, timeout=8) as response:
            states = json.load(response)
    except (OSError, ValueError):
        return {}
    if not isinstance(states, list):
        return {}
    names = {}
    for state in states:
        if not isinstance(state, dict):
            continue
        entity_id = state.get("entity_id")
        attributes = state.get("attributes")
        name = attributes.get("friendly_name") if isinstance(attributes, dict) else None
        if isinstance(entity_id, str) and isinstance(name, str):
            name = name.strip()
            if name and name != entity_id:
                names[entity_id] = name
    return names
