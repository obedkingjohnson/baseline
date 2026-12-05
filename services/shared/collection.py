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
