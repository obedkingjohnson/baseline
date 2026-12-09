"""Query API for live host metrics."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_metadata_session, get_metrics_session
from app.services import live_query
from services.shared import platform_settings as ps
from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from app.config import settings

router = APIRouter(prefix="/live", tags=["live"])
get_current_user, require_roles, _scope, _filter = make_auth_dependencies(settings)
admins = require_roles("PLATFORM_ADMIN")

HEADLINE = ["cpu.used_pct", "mem.used_pct", "swap.used_pct", "disk.used_pct", "load.1m", "uptime.seconds"]


class RetentionUpdate(BaseModel):
    raw_days: int = Field(ge=0, le=3650)
    rollup_5m_days: int = Field(ge=0, le=3650)
    rollup_1h_days: int = Field(ge=0, le=3650)


def _client(user: CurrentUser) -> str | None:
    return None if user.is_unrestricted else user.client_id


@router.get("/fleet")
async def fleet(user: CurrentUser = Depends(get_current_user),
                meta: AsyncSession = Depends(get_metadata_session),
                metrics: AsyncSession = Depends(get_metrics_session)) -> dict:
    rows = await live_query.fleet(meta, metrics, client_id=_client(user))
    return {"assets": rows}


@router.get("/retention")
async def get_retention(user: CurrentUser = Depends(admins),
                        meta: AsyncSession = Depends(get_metadata_session)) -> dict:
    del user
    return await live_query.retention_rules(meta)


@router.put("/retention")
async def put_retention(body: RetentionUpdate, user: CurrentUser = Depends(admins),
                        meta: AsyncSession = Depends(get_metadata_session),
                        metrics: AsyncSession = Depends(get_metrics_session)) -> dict:
    value = body.model_dump()
    await ps.save(meta, live_query.LIVE_RETENTION_KEY, value, user.id)
    await live_query.sync_live_retention(meta, metrics)
    return value


@router.get("/assets/{asset_id}")
async def asset_series(asset_id: str,
                       preset: str | None = Query(default=None),
                       start: datetime | None = Query(default=None, alias="from"),
                       end: datetime | None = Query(default=None, alias="to"),
                       resolution: str | None = Query(default=None),
                       metric: list[str] = Query(default=[]),
                       user: CurrentUser = Depends(get_current_user),
                       meta: AsyncSession = Depends(get_metadata_session),
                       metrics: AsyncSession = Depends(get_metrics_session)) -> dict:
    asset = await live_query.asset_for_user(meta, asset_id, client_id=user.client_id, unrestricted=user.is_unrestricted)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    names = metric or HEADLINE
    if len(names) > 40:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose 40 metrics or fewer.")
    try:
        start_at, end_at = live_query.parse_range(start, end, preset)
        payload = await live_query.series(metrics, meta, asset_id=asset_id, metrics_names=names,
                                           start=start_at, end=end_at, requested=resolution)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    payload["asset"] = asset
    payload["processes"] = await live_query.processes(metrics, asset_id, start_at, end_at)
    return payload
