"""Server-only Neon project counters. Never use the database password here."""
import logging
import math
import os
import re
import time
from datetime import datetime, timezone
from threading import Lock

import httpx


log = logging.getLogger(__name__)
_lock = Lock()
_sample = None
_expires = 0.0
_last_warning = None


def _number(name, default):
    try:
        value = float(os.getenv(name) or default)
    except ValueError:
        return default
    return value if math.isfinite(value) and value > 0 else default


def _fetch(project_id, key):
    if not re.fullmatch(r"[a-z0-9-]{1,100}", project_id):
        raise ValueError("Invalid project ID")
    response = httpx.get(
        f"https://console.neon.tech/api/v2/projects/{project_id}",
        headers={"Authorization": f"Bearer {key}"},
        timeout=4, follow_redirects=False,
    )
    response.raise_for_status()
    project = response.json()["project"]
    now = datetime.now(timezone.utc)
    start = datetime.fromisoformat(project["consumption_period_start"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(project["consumption_period_end"].replace("Z", "+00:00"))
    if not start <= now < end:
        raise ValueError("Usage period out of date")
    values = (project["data_transfer_bytes"], project["compute_time_seconds"])
    if not all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in values):
        raise ValueError("Missing or invalid counters")
    return dict(transfer_gb=values[0] / 1e9, compute_hours=values[1] / 3600,
                resets_at=end.isoformat(), checked_at=now.isoformat())


def _read(project_id, key):
    """Cache failures too. Keep a last known warning only in the same billing period."""
    global _sample, _expires
    with _lock:
        if _sample and _sample.get("resets_at"):
            if datetime.fromisoformat(_sample["resets_at"]) <= datetime.now(timezone.utc):
                _sample = None
        if _sample and time.monotonic() < _expires:
            return _sample.copy()
        try:
            _sample = {"state": "ok", **_fetch(project_id, key)}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            log.warning("Neon usage check unavailable (%s)", type(exc).__name__)
            if _sample and "checked_at" in _sample:
                _sample = {**_sample, "state": "stale"}
            else:
                _sample = {"state": "unavailable"}
        _expires = time.monotonic() + 300
        return _sample.copy()


def project_usage():
    """Free-plan defaults. Pausing scheduled runs requires an explicit threshold."""
    global _last_warning
    project_id = (os.getenv("NEON_PROJECT_ID") or "").strip()
    key = (os.getenv("NEON_USAGE_API_KEY") or "").strip()
    result = _read(project_id, key) if project_id and key else {"state": "unconfigured"}
    threshold = _number("USAGE_PAUSE_AUTO_SYNC_PERCENT", 0)
    metrics = {}
    for metric, field, limit in (
        ("transfer", "transfer_gb", _number("NEON_TRANSFER_LIMIT_GB", 5)),
        ("compute", "compute_hours", _number("NEON_COMPUTE_LIMIT_HOURS", 100)),
    ):
        value = result.pop(field, None)
        percent = value * 100 / limit if value is not None else None
        level = max((x for x in (50, 75, 90, 100) if (percent or 0) >= x), default=0)
        metrics[metric] = dict(value=value, limit=limit, percent=percent, level=level)
    pause_at = threshold if 0 < threshold <= 100 else None
    paused = bool(pause_at and any((m["percent"] or 0) >= pause_at for m in metrics.values()))
    warning = tuple(m["level"] for m in metrics.values()), paused
    if warning != _last_warning:
        _last_warning = warning
        if any(warning[0]) or paused:
            log.warning("Neon usage thresholds reached: transfer %s%%, compute %s%%, sync paused %s",
                        *warning[0], paused)
    return dict(**result, **metrics, pause_at=pause_at, paused=paused)
