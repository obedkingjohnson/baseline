"""Anomaly, forecast and explanation API for one asset."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_metadata_session, get_metrics_session
from app.services.intelligence import days_until_full, explain, find_anomalies
from app.services.live_query import asset_for_user
from services.shared.auth_deps import CurrentUser, make_auth_dependencies

router = APIRouter(prefix="/live/intelligence", tags=["intelligence"])
get_current_user, _roles, _scope, _filter = make_auth_dependencies(settings)


@router.get("/assets/{asset_id}")
async def asset_intelligence(asset_id: str, metric: str = Query("cpu.used_pct"),
                             user: CurrentUser = Depends(get_current_user),
                             meta: AsyncSession = Depends(get_metadata_session),
                             metrics: AsyncSession = Depends(get_metrics_session)) -> dict:
    asset = await asset_for_user(meta, asset_id, client_id=user.client_id, unrestricted=user.is_unrestricted)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    since = datetime.now(timezone.utc) - timedelta(days=14)
    rows = (await metrics.execute(text("""
        SELECT time, value FROM live_samples_v
        WHERE asset_id = CAST(:asset AS uuid) AND metric = :metric AND series_key = ''
          AND time >= :since
        ORDER BY time ASC
    """), {"asset": asset_id, "metric": metric, "since": since})).mappings().all()
    points = [(row["time"], float(row["value"])) for row in rows]
    disk_rows = (await metrics.execute(text("""
        SELECT time, value FROM live_samples_v
        WHERE asset_id = CAST(:asset AS uuid) AND metric = 'disk.used_pct' AND series_key = ''
          AND time >= :since
        ORDER BY time ASC
    """), {"asset": asset_id, "since": since})).mappings().all()
    latest = points[-1][1] if points else None
    return {
        "asset": asset,
        "metric": metric,
        "anomalies": find_anomalies(points)[-20:],
        "forecast_days": days_until_full([(row["time"], float(row["value"])) for row in disk_rows]),
        "explanation": explain(metric, value=latest, kind="anomaly" if metric != "disk.used_pct" else "forecast"),
    }
