"""GDPR endpoints: data export, erasure and a manual retention run."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user, require_client_admin_or_above, require_platform_admin
from app.models.audit import AuditAction
from app.models.user import RoleEnum, User
from app.services import gdpr
from app.services.audit_service import write_audit_event
from services.shared.utils.exceptions import AuthorizationError, NotFoundError, ValidationError

router = APIRouter(prefix="/users", tags=["GDPR"])
DB = Annotated[AsyncSession, Depends(get_db)]


async def _target(db: AsyncSession, actor: User, user_id: UUID) -> User:
    target = await db.get(User, user_id)
    if target is None:
        raise NotFoundError("User not found.")
    if actor.role != RoleEnum.PLATFORM_ADMIN and str(target.client_id) != str(actor.client_id):
        raise AuthorizationError("You can only manage users in your own client.")
    return target


@router.get("/me/data-export", summary="Download everything held about me (GDPR Art. 15/20)")
async def export_me(request: Request, user: Annotated[User, Depends(get_current_user)], db: DB) -> dict:
    data = await gdpr.export_user(db, user)
    await write_audit_event(db, action=AuditAction.EXPORT, actor=user, request=request,
                            resource_type="gdpr_export", resource_id=str(user.id), tenant_id=user.client_id)
    return data


@router.get("/{user_id}/data-export", summary="Export a user's personal data (admin)")
async def export_user(user_id: UUID, request: Request,
                      actor: Annotated[User, Depends(require_client_admin_or_above)], db: DB) -> dict:
    target = await _target(db, actor, user_id)
    data = await gdpr.export_user(db, target)
    await write_audit_event(db, action=AuditAction.EXPORT, actor=actor, request=request,
                            resource_type="gdpr_export", resource_id=str(user_id), tenant_id=target.client_id)
    return data


@router.post("/{user_id}/erase", status_code=status.HTTP_200_OK,
             summary="Anonymise a user (GDPR Art. 17). Irreversible.")
async def erase(user_id: UUID, request: Request,
                actor: Annotated[User, Depends(require_client_admin_or_above)], db: DB) -> dict:
    target = await _target(db, actor, user_id)
    if target.id == actor.id:
        raise ValidationError("You cannot erase your own account.")
    if target.role == RoleEnum.PLATFORM_ADMIN and actor.role != RoleEnum.PLATFORM_ADMIN:
        raise AuthorizationError("Only a platform administrator can erase a platform administrator.")
    tenant = target.client_id
    await gdpr.erase_user(db, target)
    await write_audit_event(db, action=AuditAction.DELETE, actor=actor, request=request,
                            resource_type="gdpr_erasure", resource_id=str(user_id), tenant_id=tenant)
    return {"user_id": str(user_id), "erased": True}


@router.post("/gdpr/retention/run", summary="Apply retention rules now (platform admin)")
async def run_retention(request: Request, actor: Annotated[User, Depends(require_platform_admin)], db: DB) -> dict:
    result = await gdpr.apply_retention(db)
    await write_audit_event(db, action=AuditAction.DELETE, actor=actor, request=request,
                            resource_type="retention", details=result)
    return result
