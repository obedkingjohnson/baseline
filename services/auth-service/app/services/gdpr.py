"""GDPR data-subject rights and retention (NFR 7.5).

* Export (Art. 15/20): everything held about a user as JSON: profile and
  their audit trail.
* Erasure (Art. 17): the account is anonymised rather than deleted so the
  audit trail keeps its integrity: personal fields are cleared, the email is
  replaced, credentials and MFA are destroyed, the account is deactivated,
  and the email/IP/user agent in their audit entries are removed.
* Retention: audit entries older than ``AUDIT_RETENTION_DAYS`` are deleted,
  and accounts deactivated for longer than ``ERASE_DEACTIVATED_AFTER_DAYS``
  are anonymised. Runs every ``RETENTION_INTERVAL_HOURS``.
"""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit import AuditLog
from app.models.user import User
from services.shared.security import hash_password

logger = logging.getLogger("auth.gdpr")

ERASED_DOMAIN = "erased.invalid"


def _iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, datetime) else (str(v) if v is not None and not isinstance(v, (str, int, float, bool, dict, list)) else v)


async def export_user(session: AsyncSession, user: User) -> dict:
    logs = (await session.execute(select(AuditLog).where(AuditLog.user_id == user.id)
                                  .order_by(AuditLog.created_at))).scalars().all()
    profile = {k: _iso(getattr(user, k)) for k in (
        "id", "email", "full_name", "phone", "job_title", "client_id", "mfa_enabled",
        "is_active", "last_login", "created_at", "updated_at")}
    profile["role"] = user.role.value
    profile["custom_role"] = user.custom_role.name if user.custom_role else None
    from app.services import consent as consent_svc

    consents = await consent_svc.history(session, user.id)
    return {
        "consents": {"current": consent_svc.state_from_rows(consents),
                     "history": [consent_svc.serialise(c) for c in consents]},
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "subject": profile,
        "audit_trail": [{
            "time": _iso(a.created_at), "action": getattr(a.action, "value", a.action),
            "resource_type": a.resource_type, "resource_id": a.resource_id,
            "ip_address": a.ip_address, "user_agent": a.user_agent, "details": a.details,
        } for a in logs],
        "notes": "Uploaded diagnostic files and reports belong to the client organisation, not to the individual.",
    }


async def erase_user(session: AsyncSession, user: User) -> None:
    user.email = f"erased-{user.id.hex if hasattr(user.id, 'hex') else user.id}@{ERASED_DOMAIN}"
    user.full_name = None
    user.phone = None
    user.job_title = None
    user.mfa_secret_encrypted = None
    user.mfa_enabled = False
    user.is_active = False
    user.must_change_password = True
    user.hashed_password = hash_password(secrets.token_urlsafe(32))
    await session.execute(update(AuditLog).where(AuditLog.user_id == user.id)
                          .values(user_email=None, ip_address=None, user_agent=None))
    # The consent ledger stays as proof of what was agreed, minus network identifiers.
    from app.models.consent import UserConsent

    await session.execute(update(UserConsent).where(UserConsent.user_id == user.id)
                          .values(ip_address=None, user_agent=None))
    await session.commit()
    # An erased user is signed out everywhere at once, not when the access
    # token expires.
    from app.dependencies import get_redis
    from services.shared.token_denylist import revoke_user_sessions

    await revoke_user_sessions(await get_redis(), str(user.id))


async def apply_retention(session: AsyncSession, now: datetime | None = None) -> dict:
    """Apply the retention policy edited in Settings > Security (platform
    admin). Defaults come from AUTH_AUDIT_RETENTION_DAYS and
    AUTH_ERASE_DEACTIVATED_AFTER_DAYS."""
    from app.services import policy
    from services.shared.platform_settings import RETENTION_KEY

    rules = await policy.load(session, RETENTION_KEY, fresh=True)
    audit_days = int(rules["audit_days"])
    erase_days = int(rules["erase_deactivated_after_days"])
    now = now or datetime.now(timezone.utc)
    result = {"audit_deleted": 0, "users_erased": 0, "audit_days": audit_days,
              "erase_deactivated_after_days": erase_days}
    if audit_days > 0:
        r = await session.execute(delete(AuditLog).where(
            AuditLog.created_at < now - timedelta(days=audit_days)))
        result["audit_deleted"] = r.rowcount or 0
    if erase_days > 0:
        stale = (await session.execute(select(User).where(
            User.is_active.is_(False),
            User.updated_at < now - timedelta(days=erase_days),
            ~User.email.like(f"%@{ERASED_DOMAIN}")))).scalars().all()
        for u in stale:
            await erase_user(session, u)
        result["users_erased"] = len(stale)
    await session.commit()
    logger.info("Retention applied: %s", result)
    return result


async def retention_loop() -> None:
    import asyncio

    from app.database import async_session_factory
    from services.shared import rls

    rls.set_system_request()
    while True:
        try:
            async with async_session_factory() as session:
                await apply_retention(session)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Retention run failed")
        await asyncio.sleep(max(settings.retention_interval_hours, 1) * 3600)
