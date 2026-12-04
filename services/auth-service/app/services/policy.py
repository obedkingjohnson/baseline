"""Platform security policy: password rules, session timeout, API keys.

Stored in ``platform_settings`` (see services/shared/platform_settings.py)
and edited by platform administrators in Settings > Security. Token
issuing is synchronous, so it reads the in-process cache, which the
lifespan refresh loop and every save keep current.
"""

from __future__ import annotations

import re
import secrets
import string
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from pydantic import BaseModel, Field

from app.config import settings
from services.shared import platform_settings as ps

PASSWORD_KEY = "password_policy"
SESSION_KEY = "session_policy"
API_KEY_POLICY_KEY = "api_key_policy"


class PasswordPolicy(BaseModel):
    min_length: int = Field(12, ge=8, le=128)
    require_upper: bool = True
    require_lower: bool = True
    require_digit: bool = True
    require_symbol: bool = False
    expiry_days: int = Field(0, ge=0, le=3650, description="0 = passwords never expire")


DEFAULT_SESSION_TIMEOUT_MINUTES = 240  # 4 hours


class SessionPolicy(BaseModel):
    # Idle timeout: a session with no activity for this long must sign in
    # again. It is the refresh token lifetime (each refresh restarts it), the
    # browser signs out after this long without user activity, and access
    # tokens never outlive it. Edited in Settings > Security.
    timeout_minutes: int = Field(DEFAULT_SESSION_TIMEOUT_MINUTES, ge=5, le=43200)


class ApiKeyPolicy(BaseModel):
    enabled: bool = True
    max_per_user: int = Field(10, ge=1, le=100)
    max_lifetime_days: int = Field(365, ge=0, le=3650, description="0 = keys may never expire")


class RetentionPolicy(BaseModel):
    audit_days: int = Field(ps.RETENTION_DEFAULTS["audit_days"], ge=0, le=36500)
    erase_deactivated_after_days: int = Field(0, ge=0, le=36500)
    health_days: int = Field(ps.RETENTION_DEFAULTS["health_days"], ge=0, le=36500)
    reports_days: int = Field(ps.RETENTION_DEFAULTS["reports_days"], ge=0, le=36500)


SECTIONS = {
    PASSWORD_KEY: PasswordPolicy,
    SESSION_KEY: SessionPolicy,
    API_KEY_POLICY_KEY: ApiKeyPolicy,
    ps.RETENTION_KEY: RetentionPolicy,
}


def defaults(key: str) -> Dict[str, Any]:
    d = SECTIONS[key]().model_dump()
    if key == ps.RETENTION_KEY:
        # Deployment overrides (AUTH_AUDIT_RETENTION_DAYS, ...) seed the defaults.
        d["audit_days"] = settings.audit_retention_days
        d["erase_deactivated_after_days"] = settings.erase_deactivated_after_days
    return d


def current(key: str) -> Dict[str, Any]:
    return ps.cached(key, defaults(key))


async def load(session, key: str, fresh: bool = False) -> Dict[str, Any]:
    return await ps.load(session, key, defaults(key), fresh=fresh)


async def load_all(session) -> Dict[str, Dict[str, Any]]:
    return {k: await load(session, k, fresh=True) for k in SECTIONS}


async def save(session, key: str, value: BaseModel, updated_by: str | None) -> Dict[str, Any]:
    data = value.model_dump()
    await ps.save(session, key, data, updated_by)
    return data


# ---------------------------------------------------------------------------
# Password rules
# ---------------------------------------------------------------------------

def password_errors(password: str, policy: Dict[str, Any] | None = None) -> List[str]:
    p = policy or current(PASSWORD_KEY)
    errors = []
    if len(password) < int(p["min_length"]):
        errors.append(f"at least {p['min_length']} characters")
    if p.get("require_upper") and not re.search(r"[A-Z]", password):
        errors.append("an uppercase letter")
    if p.get("require_lower") and not re.search(r"[a-z]", password):
        errors.append("a lowercase letter")
    if p.get("require_digit") and not re.search(r"\d", password):
        errors.append("a number")
    if p.get("require_symbol") and not re.search(r"[^A-Za-z0-9]", password):
        errors.append("a symbol")
    return errors


def check_password(password: str) -> None:
    from services.shared.utils.exceptions import ValidationError

    errors = password_errors(password)
    if errors:
        raise ValidationError("Password must contain " + ", ".join(errors) + ".")


def generate_temporary_password() -> str:
    """A random password that satisfies any policy the admin can configure."""
    p = current(PASSWORD_KEY)
    length = max(int(p["min_length"]), 16)
    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits, "!@#$%^&*-_"]
    chars = [secrets.choice(pool) for pool in pools]
    alphabet = "".join(pools)
    chars += [secrets.choice(alphabet) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def password_expired(user) -> bool:
    days = int(current(PASSWORD_KEY).get("expiry_days") or 0)
    if days <= 0:
        return False
    changed = user.password_changed_at or user.created_at
    if changed is None:
        return False
    if changed.tzinfo is None:
        changed = changed.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - changed > timedelta(days=days)


# ---------------------------------------------------------------------------
# Session lifetime
# ---------------------------------------------------------------------------

def session_timeout() -> timedelta:
    return timedelta(minutes=int(current(SESSION_KEY)["timeout_minutes"]))


def access_token_lifetime() -> timedelta:
    return min(timedelta(minutes=settings.access_token_expire_minutes), session_timeout())


async def refresh_loop() -> None:
    """Keep the in-process policy cache fresh (another replica may save)."""
    import asyncio
    import logging

    from app.database import async_session_factory
    from services.shared import rls

    rls.set_system_request()
    while True:
        try:
            async with async_session_factory() as session:
                await load_all(session)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger("auth.policy").warning("Policy refresh failed", exc_info=True)
        await asyncio.sleep(ps.CACHE_SECONDS)
