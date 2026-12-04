"""Best-effort audit event writer.

Audit logging must never make the primary user action fail.  Call this only
AFTER the business transaction has committed (or when no business transaction
is required).  A failed audit insert is rolled back and logged.
"""

import logging
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction, AuditLog
from app.models.user import User

logger = logging.getLogger("auth-service.audit")


def _request_meta(request: Request | None) -> tuple[str | None, str | None]:
    if request is None:
        return None, None

    # Respect the first forwarded address when behind Kong/nginx, otherwise
    # fall back to the socket peer address.
    forwarded = request.headers.get("x-forwarded-for")
    ip_address = forwarded.split(",", 1)[0].strip() if forwarded else None
    if not ip_address and request.client:
        ip_address = request.client.host

    return ip_address, request.headers.get("user-agent")


async def write_audit_event(
    db: AsyncSession,
    *,
    action: AuditAction,
    actor: User | None = None,
    request: Request | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    user_email: str | None = None,
    tenant_id: Any | None = None,
) -> None:
    """Persist one audit event without breaking the primary request on failure."""
    ip_address, user_agent = _request_meta(request)

    event = AuditLog(
        user_id=actor.id if actor is not None else None,
        user_email=(actor.email if actor is not None else user_email),
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        tenant_id=(tenant_id if tenant_id is not None else (actor.client_id if actor is not None else None)),
        details=details or {},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    try:
        db.add(event)
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception(
            "Failed to persist audit event action=%s resource_type=%s resource_id=%s",
            action.value,
            resource_type,
            resource_id,
        )
