"""
Alert Service  -  Recipient Resolution

Determines which real users should be notified when an alert escalates,
based on:
  1. Who belongs to the alert's client (or holds an unrestricted role  - 
     PLATFORM_ADMIN / CLIENT_ADMIN see every client's alerts, matching
     the same access rules already enforced elsewhere in the app).
  2. Each candidate user's own notification preferences, stored in Redis
     by core-service at key `notif:{user_id}` (see
     core-service/app/services/settings_service.py)  -  the exact same
     store, same key format, read directly rather than duplicated.

alert-service has no user data of its own, so it asks auth-service's
internal notification-candidates endpoint, authenticating with the shared
X-Internal-Token header. No user token is minted.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import List, Optional

import httpx
import redis.asyncio as redis_lib

from app.config import get_settings
from services.shared.internal_auth import internal_headers

logger = logging.getLogger("alert-service.recipients")
settings = get_settings()

# Only platform admins see every client. Client admins are tenant-scoped.
_UNRESTRICTED_ROLES = {"PLATFORM_ADMIN"}

_DEFAULT_PREFS = {
    "in_platform_enabled": True,
    "email_enabled": True,
    "webhook_enabled": False,
    "alert_notifications": True,
    "webhook_url": None,
}

_redis_client: Optional[redis_lib.Redis] = None


def _get_redis() -> redis_lib.Redis:
    global _redis_client
    if _redis_client is None:
        # Same connection pattern as core-service's settings_service.py  - 
        # same redis_url default (db 0), same decode_responses=True, so
        # this reads the identical keys core-service writes.
        _redis_client = redis_lib.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


@dataclass
class Recipient:
    user_id: str
    email: Optional[str]  # None if email notifications are off for this user
    in_app: bool


async def _fetch_candidate_users(client_id: str) -> List[dict]:
    """All users who could plausibly be notified for this client: an
    unrestricted admin role, or explicitly assigned to this client."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{settings.auth_service_url}/api/v1/internal/users/notification-candidates",
                params={"client_id": str(client_id)} if client_id else {},
                headers=internal_headers(settings),
            )
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as exc:
        logger.error("Failed to fetch users from auth-service: %s", exc)
        return []

    candidates = []
    for u in data.get("items", []):
        if not u.get("is_active", True):
            continue
        role = u.get("role")
        user_client_id = u.get("client_id")
        if role in _UNRESTRICTED_ROLES or (
                user_client_id and str(user_client_id) == str(client_id)
        ):
            candidates.append(u)
    return candidates


async def _get_user_prefs(user_id: str) -> dict:
    """Read a user's real notification preferences from Redis  -  the same
    key core-service's Notification Settings tab reads/writes."""
    key = f"notif:{user_id}"
    try:
        raw = await _get_redis().get(key)
        if raw:
            return json.loads(raw)
    except Exception as exc:
        logger.warning("Failed to read %s from Redis: %s", key, exc)
    return dict(_DEFAULT_PREFS)


async def resolve_recipients(client_id: str) -> List[Recipient]:
    """Return the real, opted-in recipients for an alert on this client.

    Only includes users who currently have alert_notifications enabled.
    Each recipient's email is populated only if that specific channel is
    enabled in their own preferences  -  callers should treat a None value
    as "don't send this channel to this user", not an error. WhatsApp
    isn't included here since there's no real per-user preference for it
    yet in Settings.tsx  -  it stays configurable only at the policy level
    (AlertPolicy.notify_channels) until a real user-level toggle exists.
    """
    candidates = await _fetch_candidate_users(client_id)
    resolved: List[Recipient] = []

    for u in candidates:
        prefs = await _get_user_prefs(u["id"])
        if not prefs.get("alert_notifications", True):
            continue
        # GDPR: an objection recorded in auth-service's consent ledger wins
        # over the settings toggle (see auth-service app/services/consent.py).
        consents = u.get("consents") or {}
        email_ok = prefs.get("email_enabled", True) and consents.get("alert_email", True)

        resolved.append(
            Recipient(
                user_id=u["id"],
                email=u.get("email") if email_ok else None,
                in_app=prefs.get("in_platform_enabled", True),
            )
        )

    logger.info(
        "Resolved %d notification recipient(s) for client %s (from %d candidate(s))",
        len(resolved),
        client_id,
        len(candidates),
    )
    return resolved