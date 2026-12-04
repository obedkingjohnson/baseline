"""Custom roles (FR-U-005): create permission sets and assign them to users."""

from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import require_client_admin_or_above
from app.models.audit import AuditAction
from app.models.role import CustomRole
from app.models.user import RoleEnum, User
from app.services.audit_service import write_audit_event
from services.shared import permissions as P
from services.shared.utils.exceptions import AuthorizationError, NotFoundError, ValidationError

router = APIRouter(prefix="/users", tags=["Roles"])
Admin = Annotated[User, Depends(require_client_admin_or_above)]
DB = Annotated[AsyncSession, Depends(get_db)]


class RoleIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    description: Optional[str] = Field(None, max_length=2000)
    permissions: list[str] = Field(..., min_length=1, max_length=60)
    client_id: Optional[UUID] = None

    @field_validator("permissions")
    @classmethod
    def _valid(cls, v: list[str]) -> list[str]:
        bad = [p for p in v if not P.valid(p)]
        if bad:
            raise ValueError(f"Unknown permissions: {', '.join(bad)}")
        return sorted(set(v))


class RoleOut(RoleIn):
    model_config = ConfigDict(from_attributes=True)
    id: UUID


class Assign(BaseModel):
    custom_role_id: Optional[UUID] = None


def _is_platform(u: User) -> bool:
    return u.role == RoleEnum.PLATFORM_ADMIN


def _can_edit(u: User, role: CustomRole) -> None:
    if not _is_platform(u) and (role.client_id is None or str(role.client_id) != str(u.client_id)):
        raise AuthorizationError("You can only change roles defined for your own client.")


@router.get("/custom-roles/permissions", summary="Permission catalogue for custom roles")
async def catalogue(_: Admin) -> dict:
    return {"resources": list(P.RESOURCES), "operations": list(P.OPERATIONS),
            "format": "<resource>:<operation>, either part may be *"}


@router.get("/custom-roles", response_model=list[RoleOut])
async def list_roles(user: Admin, db: DB):
    stmt = select(CustomRole).order_by(CustomRole.name)
    if not _is_platform(user):
        stmt = stmt.where((CustomRole.client_id.is_(None)) | (CustomRole.client_id == user.client_id))
    return [RoleOut.model_validate(r) for r in (await db.execute(stmt)).scalars().all()]


@router.post("/custom-roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
async def create_role(body: RoleIn, request: Request, user: Admin, db: DB):
    client_id = body.client_id if _is_platform(user) else user.client_id
    if not _is_platform(user) and body.client_id and str(body.client_id) != str(user.client_id):
        raise AuthorizationError("You can only create roles for your own client.")
    role = CustomRole(name=body.name, description=body.description, permissions=body.permissions,
                      client_id=client_id)
    db.add(role)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ValidationError("A role with this name already exists.")
    await db.refresh(role)
    await write_audit_event(db, action=AuditAction.CREATE, actor=user, request=request, resource_type="custom_role",
                            resource_id=str(role.id), details={"name": role.name, "permissions": role.permissions},
                            tenant_id=role.client_id)
    return RoleOut.model_validate(role)


async def _get(db: AsyncSession, role_id: UUID) -> CustomRole:
    role = await db.get(CustomRole, role_id)
    if role is None:
        raise NotFoundError("Role not found.")
    return role


@router.put("/custom-roles/{role_id}", response_model=RoleOut)
async def update_role(role_id: UUID, body: RoleIn, request: Request, user: Admin, db: DB):
    role = await _get(db, role_id)
    _can_edit(user, role)
    role.name, role.description, role.permissions = body.name, body.description, body.permissions
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ValidationError("A role with this name already exists.")
    await db.refresh(role)
    await write_audit_event(db, action=AuditAction.UPDATE, actor=user, request=request, resource_type="custom_role",
                            resource_id=str(role.id), details={"permissions": role.permissions},
                            tenant_id=role.client_id)
    return RoleOut.model_validate(role)


@router.delete("/custom-roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_role(role_id: UUID, request: Request, user: Admin, db: DB):
    role = await _get(db, role_id)
    _can_edit(user, role)
    tenant = role.client_id
    await db.delete(role)
    await db.commit()
    await write_audit_event(db, action=AuditAction.DELETE, actor=user, request=request, resource_type="custom_role",
                            resource_id=str(role_id), tenant_id=tenant)


@router.put("/{user_id}/custom-role", summary="Assign or clear a user's custom role")
async def assign_role(user_id: UUID, body: Assign, request: Request, user: Admin, db: DB) -> dict:
    target = await db.get(User, user_id)
    if target is None:
        raise NotFoundError("User not found.")
    if not _is_platform(user) and str(target.client_id) != str(user.client_id):
        raise AuthorizationError("You can only manage users in your own client.")
    if target.role == RoleEnum.PLATFORM_ADMIN and body.custom_role_id:
        raise ValidationError("Platform administrators cannot be given a custom role.")
    if body.custom_role_id:
        role = await _get(db, body.custom_role_id)
        if role.client_id is not None and str(role.client_id) != str(target.client_id):
            raise ValidationError("That role belongs to a different client.")
    target.custom_role_id = body.custom_role_id
    await db.commit()
    await write_audit_event(db, action=AuditAction.UPDATE, actor=user, request=request, resource_type="user",
                            resource_id=str(user_id), details={"custom_role_id": str(body.custom_role_id)},
                            tenant_id=target.client_id)
    return {"user_id": str(user_id), "custom_role_id": str(body.custom_role_id) if body.custom_role_id else None}
