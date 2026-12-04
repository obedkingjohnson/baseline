"""Platform-wide settings stored in the ``platform_settings`` table.

The table lives in the metadata database and has no tenant column. It is
written only by auth-service platform-admin endpoints; any service may read
it. Values are JSON objects; missing keys fall back to the caller's
defaults. Reads are cached in-process for ``CACHE_SECONDS`` so a hot path
(token issue, retention loop) does not hit the database every time.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, Optional

from sqlalchemy import text

CACHE_SECONDS = 30.0
_cache: Dict[str, tuple[float, Dict[str, Any]]] = {}


def _merge(defaults: Dict[str, Any], stored: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(defaults)
    for k, v in (stored or {}).items():
        if k in defaults:
            out[k] = v
    return out


def cached(key: str, defaults: Dict[str, Any]) -> Dict[str, Any]:
    """Last loaded value (or the defaults); never touches the database."""
    hit = _cache.get(key)
    return _merge(defaults, hit[1] if hit else None)


def remember(key: str, value: Dict[str, Any]) -> None:
    _cache[key] = (time.monotonic(), dict(value))


def forget(key: Optional[str] = None) -> None:
    if key is None:
        _cache.clear()
    else:
        _cache.pop(key, None)


async def load(session, key: str, defaults: Dict[str, Any], *, fresh: bool = False) -> Dict[str, Any]:
    hit = _cache.get(key)
    if hit and not fresh and time.monotonic() - hit[0] < CACHE_SECONDS:
        return _merge(defaults, hit[1])
    try:
        row = (await session.execute(text("SELECT value FROM platform_settings WHERE key = :k"),
                                     {"k": key})).scalar_one_or_none()
    except Exception:
        # Table not created yet (auth-service migration pending): defaults.
        await session.rollback()
        return dict(defaults)
    stored = (json.loads(row) if isinstance(row, str) else row) or {}
    remember(key, stored)
    return _merge(defaults, stored)


async def save(session, key: str, value: Dict[str, Any], updated_by: Optional[str] = None) -> None:
    await session.execute(
        text("INSERT INTO platform_settings (key, value, updated_by, updated_at) "
             "VALUES (:k, CAST(:v AS JSONB), :u, now()) "
             "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, "
             "updated_by = EXCLUDED.updated_by, updated_at = now()"),
        {"k": key, "v": json.dumps(value), "u": updated_by})
    await session.commit()
    remember(key, value)


# Retention policy is read by auth (audit, accounts), analytics (metrics)
# and report-service (generated reports). 0 disables a rule.
RETENTION_KEY = "retention_policy"
RETENTION_DEFAULTS: Dict[str, Any] = {
    "audit_days": 2555,                 # 7 years (NFR 7.5)
    "erase_deactivated_after_days": 0,
    "health_days": 395,                 # 13 months of full-resolution metrics
    "reports_days": 730,
}
