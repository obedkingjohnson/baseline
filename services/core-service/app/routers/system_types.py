"""System type & version management  -  replaces the hardcoded
SYSTEM_TYPE_MAP / SYSTEM_TYPES arrays previously duplicated in
ClientDetail.tsx and Scripts.tsx.

NOTE: This router mirrors the nested business-units/system-groups CRUD
pattern (POST/PUT/DELETE, same-shape responses) inferred from
ClientDetail.tsx's calls, since the actual scripts.py router wasn't
available to copy conventions from directly. If your existing routers use
a different auth dependency or response envelope, align this file to
match rather than the reverse.
"""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings as app_settings
from app.database import get_db
from services.shared.auth_deps import make_auth_dependencies
from app.models.system_type import SystemType, SystemVersion

_get_current_user, _require_roles = make_auth_dependencies(app_settings)[:2]
# The catalogue is global: every tenant reads it, only platform admins change it.
_admin_only = [Depends(_require_roles("PLATFORM_ADMIN"))]
router = APIRouter(prefix="/system-types", tags=["System Types"], dependencies=[Depends(_get_current_user)])


# ============================================================================
# Schemas
# ============================================================================

class SystemVersionResponse(BaseModel):
    id: UUID
    label: str
    sort_order: int

    model_config = {"from_attributes": True}


class SystemTypeResponse(BaseModel):
    id: UUID
    code: str
    label: str
    category: str
    is_active: bool
    versions: List[SystemVersionResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class SystemTypeCreate(BaseModel):
    code: str
    label: str
    category: str = "other"
    is_active: bool = True


class SystemTypeUpdate(BaseModel):
    code: Optional[str] = None
    label: Optional[str] = None
    category: Optional[str] = None
    is_active: Optional[bool] = None


class SystemVersionCreate(BaseModel):
    label: str
    sort_order: int = 0


# ============================================================================
# System Types
# ============================================================================

@router.get("/", response_model=List[SystemTypeResponse])
async def list_system_types(
        session: AsyncSession = Depends(get_db),
) -> List[SystemType]:
    """All system types with their versions  -  drives every system-type
    dropdown across the app (Scripts, Asset creation)."""
    result = await session.execute(
        select(SystemType)
        .options(selectinload(SystemType.versions))
        .order_by(SystemType.label)
    )
    return list(result.scalars().unique().all())


@router.post("/", dependencies=_admin_only, response_model=SystemTypeResponse, status_code=status.HTTP_201_CREATED)
async def create_system_type(
        req: SystemTypeCreate,
        session: AsyncSession = Depends(get_db),
) -> SystemType:
    existing = await session.execute(select(SystemType).where(SystemType.code == req.code))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"System type with code '{req.code}' already exists",
        )
    system_type = SystemType(
        code=req.code, label=req.label, category=req.category, is_active=req.is_active
    )
    session.add(system_type)
    await session.commit()
    result = await session.execute(
        select(SystemType)
        .options(selectinload(SystemType.versions))
        .where(SystemType.id == system_type.id)
    )
    return result.scalar_one()


@router.put("/{system_type_id}", dependencies=_admin_only, response_model=SystemTypeResponse)
async def update_system_type(
        system_type_id: UUID,
        req: SystemTypeUpdate,
        session: AsyncSession = Depends(get_db),
) -> SystemType:
    result = await session.execute(
        select(SystemType)
        .options(selectinload(SystemType.versions))
        .where(SystemType.id == system_type_id)
    )
    system_type = result.scalar_one_or_none()
    if system_type is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="System type not found")

    if req.code is not None:
        system_type.code = req.code
    if req.label is not None:
        system_type.label = req.label
    if req.category is not None:
        system_type.category = req.category
    if req.is_active is not None:
        system_type.is_active = req.is_active

    await session.commit()
    result = await session.execute(
        select(SystemType)
        .options(selectinload(SystemType.versions))
        .where(SystemType.id == system_type_id)
    )
    return result.scalar_one()


@router.delete("/{system_type_id}", dependencies=_admin_only, status_code=status.HTTP_204_NO_CONTENT)
async def delete_system_type(
        system_type_id: UUID,
        session: AsyncSession = Depends(get_db),
) -> None:
    result = await session.execute(select(SystemType).where(SystemType.id == system_type_id))
    system_type = result.scalar_one_or_none()
    if system_type is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="System type not found")
    # Deliberately no "in use" check here (e.g. existing scripts/assets
    # already tagged with this code)  -  add one before enabling delete in
    # production if that matters, since it would silently orphan the
    # human-readable label for any existing rows referencing this code.
    await session.delete(system_type)
    await session.commit()


# ============================================================================
# System Versions (nested under a type)
# ============================================================================

@router.post(
    "/{system_type_id}/versions", dependencies=_admin_only,
    response_model=SystemTypeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_system_version(
        system_type_id: UUID,
        req: SystemVersionCreate,
        session: AsyncSession = Depends(get_db),
) -> SystemType:
    result = await session.execute(select(SystemType).where(SystemType.id == system_type_id))
    system_type = result.scalar_one_or_none()
    if system_type is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="System type not found")

    session.add(SystemVersion(system_type_id=system_type_id, label=req.label, sort_order=req.sort_order))
    await session.commit()
    result = await session.execute(
        select(SystemType)
        .options(selectinload(SystemType.versions))
        .where(SystemType.id == system_type_id)
    )
    return result.scalar_one()


@router.delete(
    "/{system_type_id}/versions/{version_id}", dependencies=_admin_only,
    response_model=SystemTypeResponse,
)
async def delete_system_version(
        system_type_id: UUID,
        version_id: UUID,
        session: AsyncSession = Depends(get_db),
) -> SystemType:
    result = await session.execute(
        select(SystemVersion).where(
            SystemVersion.id == version_id, SystemVersion.system_type_id == system_type_id
        )
    )
    version = result.scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")

    await session.delete(version)
    await session.commit()
    result = await session.execute(
        select(SystemType)
        .options(selectinload(SystemType.versions))
        .where(SystemType.id == system_type_id)
    )
    return result.scalar_one()