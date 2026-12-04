"""Audit log router  -  query and export tenant-scoped audit events."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.audit import AuditAction, AuditLog
from app.models.user import RoleEnum, User
from app.schemas.audit import AuditResponse
from app.services.audit_service import write_audit_event
from pydantic import BaseModel
from services.shared import rls
from services.shared.utils.exceptions import AuthorizationError

router = APIRouter(prefix="/audit", tags=["Audit"])


# Who may read the audit trail (BRD section 8, least privilege):
#   PLATFORM_ADMIN  every tenant ("access all audit logs")
#   AUDITOR         every tenant when not assigned to a client, otherwise
#                   that client ("read-only access to all audit logs")
#   CLIENT_ADMIN    their own client ("access all data for their organisation")
#   OPERATOR, READ_ONLY  no access; everyone sees their own sign-ins at
#                   GET /auth/login-history.
AUDIT_READERS = (RoleEnum.PLATFORM_ADMIN, RoleEnum.AUDITOR, RoleEnum.CLIENT_ADMIN)


def _all_tenants(user: User) -> bool:
    return user.role == RoleEnum.PLATFORM_ADMIN or (
        user.role == RoleEnum.AUDITOR and user.client_id is None)


async def _authorise_read(user: User, db: AsyncSession) -> None:
    if user.role not in AUDIT_READERS:
        raise AuthorizationError("Your role cannot view the audit log.")
    if user.role == RoleEnum.AUDITOR and user.client_id is None:
        # Row-level security only lets platform admins see every tenant, so
        # an unassigned auditor's read runs as a trusted, read-only lookup.
        await db.commit()
        rls.set_system_request()


def _tenant_scoped(stmt, current_user: User):
    if not _all_tenants(current_user):
        if current_user.client_id is None:
            return stmt.where(False)
        return stmt.where(AuditLog.tenant_id == current_user.client_id)
    return stmt


class AuditEventCreate(BaseModel):
    action: str
    resource_type: str
    resource_id: str | None = None
    tenant_id: UUID | None = None
    details: dict[str, Any] = {}


@router.post("/events", status_code=status.HTTP_201_CREATED, summary="Record a cross-service audit event")
async def record_audit_event(
    payload: AuditEventCreate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        action = AuditAction(payload.action.strip().lower())
    except ValueError:
        action = AuditAction.UPDATE
    await write_audit_event(
        db, action=action, actor=current_user, request=request,
        resource_type=payload.resource_type, resource_id=payload.resource_id,
        tenant_id=payload.tenant_id, details=payload.details,
    )
    return {"recorded": True}


@router.get(
    "/",
    status_code=status.HTTP_200_OK,
    summary="List audit logs",
    description="Paginated, tenant-scoped audit log search.",
)
async def list_audit_logs(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    search: str | None = None,
    user_id: UUID | None = None,
    user_email: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    tenant_id: UUID | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
) -> dict:
    await _authorise_read(current_user, db)
    stmt = _tenant_scoped(select(AuditLog), current_user)

    if _all_tenants(current_user) and tenant_id is not None:
        stmt = stmt.where(AuditLog.tenant_id == tenant_id)
    if user_id is not None:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if user_email:
        stmt = stmt.where(AuditLog.user_email.ilike(f"%{user_email.strip()}%"))
    if action:
        normalized = action.strip().lower()
        try:
            stmt = stmt.where(AuditLog.action == AuditAction(normalized))
        except ValueError:
            stmt = stmt.where(False)
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
    if start_date is not None:
        stmt = stmt.where(AuditLog.created_at >= start_date)
    if end_date is not None:
        stmt = stmt.where(AuditLog.created_at <= end_date)
    if search:
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                AuditLog.user_email.ilike(q),
                AuditLog.resource_type.ilike(q),
                AuditLog.resource_id.ilike(q),
                AuditLog.ip_address.ilike(q),
            )
        )

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    result = await db.execute(
        stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    records = result.scalars().all()
    pages = max(1, (total + page_size - 1) // page_size)

    return {
        "items": [AuditResponse.model_validate(record).model_dump(mode="json") for record in records],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


@router.get(
    "/summary",
    status_code=status.HTTP_200_OK,
    summary="Audit log summary",
)
async def audit_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    await _authorise_read(current_user, db)
    base = _tenant_scoped(select(AuditLog), current_user)
    rows = (await db.execute(base.order_by(AuditLog.created_at.desc()).limit(5000))).scalars().all()

    today = datetime.now().astimezone().date()
    today_rows = [r for r in rows if r.created_at.astimezone().date() == today]
    active_users = {str(r.user_id) for r in today_rows if r.user_id is not None}
    failed_logins = sum(
        1 for r in rows
        if r.action == AuditAction.LOGIN and isinstance(r.details, dict) and r.details.get("status") == "failure"
    )
    destructive = sum(1 for r in rows if r.action == AuditAction.DELETE)

    return {
        "events_today": len(today_rows),
        "active_users_today": len(active_users),
        "destructive_actions": destructive,
        "failed_logins": failed_logins,
    }
