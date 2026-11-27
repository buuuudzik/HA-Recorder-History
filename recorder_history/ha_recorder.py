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
