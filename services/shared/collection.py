"""Automatic collection modes.

Uploads stay available for every client and asset. Automation is off until a
client or an asset opts in. These helpers are shared so enrolment and the
Settings page agree on the effective mode.
"""

from __future__ import annotations

import hashlib
import hmac

CLIENT_MODES = ("off", "scheduled", "always_on")
ASSET_MODES = ("inherit", "off", "scheduled", "always_on")
AUTOMATED_MODES = ("scheduled", "always_on")

SCHEDULE_SECONDS = (3600, 21600, 86400)
AGENT_SECONDS = (30, 60, 300)
STALE_SECONDS = (900, 3600, 7200, 21600, 86400, 259200)
REFRESH_VALUES = ("off", "30", "60", "300")

DEFAULT_SCHEDULE = 3600
DEFAULT_AGENT = 60
DEFAULT_STALE = 7200
DEFAULT_GRADE = 3600
DEFAULT_LIVE_INTERVAL = 15
MIN_LIVE_INTERVAL = 5
MAX_LIVE_INTERVAL = 3600

LIVE_MODES = ("inherit", "on", "off")

TOKEN_PREFIX = "bl_enr_"
CREDENTIAL_PREFIX = "bl_ast_"

MODE_LABELS = {
    "off": "Off",
    "scheduled": "Scheduled collector",
    "always_on": "Always-on agent",
    "inherit": "Inherit from client",
}


def hash_secret(raw: str) -> str:
    """SHA-256 hex of a token. The raw value is never stored."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def secrets_match(stored_hash: str, raw: str) -> bool:
    if not stored_hash or not raw:
        return False
    return hmac.compare_digest(stored_hash, hash_secret(raw))


def effective_mode(client_mode: str | None, asset_mode: str | None) -> str:
    """Asset override wins. Inherit uses the client setting. Unknown values are off."""
    client = client_mode if client_mode in CLIENT_MODES else "off"
    asset = asset_mode if asset_mode in ASSET_MODES else "inherit"
    if asset == "inherit":
        return client
    return asset


def mode_is_automated(mode: str | None) -> bool:
    return mode in AUTOMATED_MODES


def accepts_automation(client_mode: str | None, asset_mode: str | None, requested: str) -> bool:
    """True when this asset should accept an automated run of ``requested``."""
    if requested not in AUTOMATED_MODES:
        return False
    return effective_mode(client_mode, asset_mode) == requested


def clamp_live_interval(value) -> int:
    """Live samples default to 15 seconds and never go below 5."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_LIVE_INTERVAL
    return min(MAX_LIVE_INTERVAL, max(MIN_LIVE_INTERVAL, number))


def effective_live(client_enabled, asset_mode: str | None) -> bool:
    """Asset override wins. Inherit uses the client switch. Unknown values stay off."""
    mode = asset_mode if asset_mode in LIVE_MODES else "inherit"
    if mode == "on":
        return True
    if mode == "off":
        return False
    return bool(client_enabled)


def agent_online(last_seen, *, live: bool, interval_seconds: int, stale_after_seconds: int, now) -> bool:
    """Online when the last check-in is inside the live window, or the stale window otherwise."""
    if last_seen is None or now is None:
        return False
    if getattr(last_seen, "tzinfo", None) is None and getattr(now, "tzinfo", None) is not None:
        from datetime import timezone
        last_seen = last_seen.replace(tzinfo=timezone.utc)
    window = max(clamp_live_interval(interval_seconds) * 3, 45) if live else max(int(stale_after_seconds or DEFAULT_STALE), 45)
    return (now - last_seen).total_seconds() <= window
