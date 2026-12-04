"""Consent endpoints: list purposes, read state and history, grant, withdraw."""

from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user, require_client_admin_or_above
from app.models.audit import AuditAction
from app.models.user import RoleEnum, User
from app.services import consent as svc
from app.services.audit_service import _request_meta, write_audit_event
from services.shared.utils.exceptions import AuthorizationError, NotFoundError, ValidationError

router = APIRouter(tags=["Consent"])
DB = Annotated[AsyncSession, Depends(get_db)]


class ConsentIn(BaseModel):
    purpose: str = Field(..., max_length=40)
    granted: bool
    policy_version: Optional[str] = Field(default=None, max_length=20)


@router.get("/consents/purposes", summary="Processing purposes and their lawful basis")
async def purposes() -> dict:
    return {"policy_version": svc.POLICY_VERSION, "items": [
        {"purpose": p.key, "title": p.title, "basis": p.basis, "default": p.default,
         "description": p.description} for p in svc.PURPOSES.values()]}


@router.get("/users/me/consents", summary="My consent choices and their history")
async def my_consents(user: Annotated[User, Depends(get_current_user)], db: DB) -> dict:
    return {"items": await svc.current_state(db, user.id),
            "history": [svc.serialise(r) for r in await svc.history(db, user.id)]}


async def _record(db, request, actor: User, target: User, body: ConsentIn, source: str) -> dict:
    if body.purpose not in svc.PURPOSES:
        raise ValidationError(f"Unknown purpose '{body.purpose}'.")
    ip, ua = _request_meta(request)
    row = await svc.record(db, user=target, purpose=body.purpose, granted=body.granted,
                           policy_version=body.policy_version, source=source,
                           recorded_by=actor.id, ip=ip, user_agent=ua)
    await write_audit_event(db, action=AuditAction.UPDATE, actor=actor, request=request,
                            resource_type="consent", resource_id=str(target.id), tenant_id=target.client_id,
                            details={"purpose": body.purpose, "granted": body.granted,
                                     "policy_version": row.policy_version, "source": source})
    return svc.serialise(row)


@router.post("/users/me/consents", status_code=201, summary="Grant or withdraw consent for a purpose")
async def set_my_consent(body: ConsentIn, request: Request,
                         user: Annotated[User, Depends(get_current_user)], db: DB) -> dict:
    return await _record(db, request, user, user, body, "web")


@router.delete("/users/me/consents/{purpose}", summary="Withdraw consent for a purpose")
async def withdraw_my_consent(purpose: str, request: Request,
                              user: Annotated[User, Depends(get_current_user)], db: DB) -> dict:
    return await _record(db, request, user, user, ConsentIn(purpose=purpose, granted=False), "web")


async def _target(db: AsyncSession, actor: User, user_id: UUID) -> User:
    target = await db.get(User, user_id)
    if target is None:
        raise NotFoundError("User not found.")
    if actor.role != RoleEnum.PLATFORM_ADMIN and str(target.client_id) != str(actor.client_id):
        raise AuthorizationError("You can only manage users in your own client.")
    return target


@router.get("/users/{user_id}/consents", summary="A user's consent state and history (admin)")
async def user_consents(user_id: UUID, actor: Annotated[User, Depends(require_client_admin_or_above)], db: DB) -> dict:
    target = await _target(db, actor, user_id)
    return {"items": await svc.current_state(db, target.id),
            "history": [svc.serialise(r) for r in await svc.history(db, target.id)]}


@router.post("/users/{user_id}/consents", status_code=201,
             summary="Record a withdrawal received outside the app (admin). Admins cannot grant on a user's behalf.")
async def admin_record(user_id: UUID, body: ConsentIn, request: Request,
                       actor: Annotated[User, Depends(require_client_admin_or_above)], db: DB) -> dict:
    target = await _target(db, actor, user_id)
    if body.granted and target.id != actor.id:
        raise AuthorizationError("Consent can only be given by the person themselves.")
    return await _record(db, request, actor, target, body, "admin")
