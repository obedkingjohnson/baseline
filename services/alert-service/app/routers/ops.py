"""Maintenance windows, on-call rotations and alert groups."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.ops import MaintenanceWindow, OnCallSchedule
from app.services import ops_service
from services.shared.auth_deps import CurrentUser, make_auth_dependencies

router = APIRouter()
get_current_user, require_roles, _scope, effective_client_filter = make_auth_dependencies(get_settings())
manage = require_roles("PLATFORM_ADMIN", "CLIENT_ADMIN", "OPERATOR")


def _own(client_id, user: CurrentUser) -> None:
    if not user.is_unrestricted and str(client_id) != user.client_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this client.")


async def _get(session: AsyncSession, model, item_id, user: CurrentUser):
    row = await session.get(model, item_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    _own(row.client_id, user)
    return row


# ── Maintenance windows ──────────────────────────────────────────────

class WindowIn(BaseModel):
    client_id: uuid.UUID
    asset_id: Optional[uuid.UUID] = None
    name: str = Field(..., min_length=1, max_length=120)
    reason: Optional[str] = Field(None, max_length=2000)
    starts_at: datetime
    ends_at: datetime

    @model_validator(mode="after")
    def _order(self):
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError("starts_at and ends_at must include a timezone")
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class WindowOut(WindowIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    created_by: Optional[uuid.UUID] = None
    active: bool = False


def _window_out(w: MaintenanceWindow) -> WindowOut:
    out = WindowOut.model_validate(w)
    now = ops_service._now()
    out.active = w.starts_at <= now < w.ends_at
    return out


@router.get("/maintenance-windows", response_model=List[WindowOut])
async def list_windows(client_id: Optional[uuid.UUID] = None, include_past: bool = False,
                       session: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    scope = effective_client_filter(user, str(client_id) if client_id else None)
    stmt = select(MaintenanceWindow).order_by(MaintenanceWindow.starts_at.desc())
    if scope:
        stmt = stmt.where(MaintenanceWindow.client_id == uuid.UUID(scope))
    if not include_past:
        stmt = stmt.where(MaintenanceWindow.ends_at > ops_service._now())
    return [_window_out(w) for w in (await session.execute(stmt)).scalars().all()]


@router.post("/maintenance-windows", response_model=WindowOut, status_code=status.HTTP_201_CREATED)
async def create_window(body: WindowIn, session: AsyncSession = Depends(get_db), user: CurrentUser = Depends(manage)):
    _own(body.client_id, user)
    w = MaintenanceWindow(**body.model_dump(), created_by=uuid.UUID(user.id) if user.id else None)
    session.add(w)
    await session.commit()
    await session.refresh(w)
    return _window_out(w)


@router.put("/maintenance-windows/{window_id}", response_model=WindowOut)
async def update_window(window_id: uuid.UUID, body: WindowIn, session: AsyncSession = Depends(get_db),
                        user: CurrentUser = Depends(manage)):
    """Edit a window in place. Same roles and tenancy as create: the caller
    must own both the window's current client and the client it moves to."""
    w = await _get(session, MaintenanceWindow, window_id, user)
    _own(body.client_id, user)
    w.client_id, w.asset_id, w.name, w.reason = body.client_id, body.asset_id, body.name, body.reason
    w.starts_at, w.ends_at = body.starts_at, body.ends_at
    await session.commit()
    await session.refresh(w)
    return _window_out(w)


@router.delete("/maintenance-windows/{window_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_window(window_id: uuid.UUID, session: AsyncSession = Depends(get_db), user: CurrentUser = Depends(manage)):
    await session.delete(await _get(session, MaintenanceWindow, window_id, user))
    await session.commit()


# ── On-call rotations ────────────────────────────────────────────────

class Member(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: Optional[str] = Field(None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    phone: Optional[str] = Field(None, pattern=r"^\+[1-9]\d{6,14}$", description="E.164")


class ScheduleIn(BaseModel):
    client_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=120)
    members: List[Member] = Field(..., min_length=1, max_length=50)
    rotation_hours: int = Field(168, ge=1, le=24 * 31)
    starts_at: datetime
    is_active: bool = True


class ScheduleOut(ScheduleIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    current: Optional[dict] = None


def _sched_out(s: OnCallSchedule) -> ScheduleOut:
    out = ScheduleOut.model_validate(s)
    out.current = ops_service.on_call(s)
    return out


@router.get("/oncall", response_model=List[ScheduleOut])
async def list_schedules(client_id: Optional[uuid.UUID] = None, session: AsyncSession = Depends(get_db),
                         user: CurrentUser = Depends(get_current_user)):
    scope = effective_client_filter(user, str(client_id) if client_id else None)
    stmt = select(OnCallSchedule).order_by(OnCallSchedule.name)
    if scope:
        stmt = stmt.where(OnCallSchedule.client_id == uuid.UUID(scope))
    return [_sched_out(s) for s in (await session.execute(stmt)).scalars().all()]


@router.post("/oncall", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
async def create_schedule(body: ScheduleIn, session: AsyncSession = Depends(get_db), user: CurrentUser = Depends(manage)):
    _own(body.client_id, user)
    data = body.model_dump(mode="json")
    data["client_id"], data["starts_at"] = body.client_id, body.starts_at
    s = OnCallSchedule(**data)
    session.add(s)
    await session.commit()
    await session.refresh(s)
    return _sched_out(s)


@router.put("/oncall/{schedule_id}", response_model=ScheduleOut)
async def update_schedule(schedule_id: uuid.UUID, body: ScheduleIn, session: AsyncSession = Depends(get_db),
                          user: CurrentUser = Depends(manage)):
    s = await _get(session, OnCallSchedule, schedule_id, user)
    _own(body.client_id, user)
    s.name, s.rotation_hours, s.starts_at, s.is_active = body.name, body.rotation_hours, body.starts_at, body.is_active
    s.members = [m.model_dump(mode="json") for m in body.members]
    await session.commit()
    await session.refresh(s)
    return _sched_out(s)


@router.delete("/oncall/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schedule(schedule_id: uuid.UUID, session: AsyncSession = Depends(get_db), user: CurrentUser = Depends(manage)):
    await session.delete(await _get(session, OnCallSchedule, schedule_id, user))
    await session.commit()


# ── Groups ───────────────────────────────────────────────────────────

@router.get("/groups")
async def alert_groups(client_id: Optional[uuid.UUID] = Query(None), session: AsyncSession = Depends(get_db),
                       user: CurrentUser = Depends(get_current_user)):
    scope = effective_client_filter(user, str(client_id) if client_id else None)
    items = await ops_service.list_groups(session, uuid.UUID(scope) if scope else None)
    return {"items": items, "total": len(items)}
