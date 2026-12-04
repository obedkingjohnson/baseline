"""Maintenance-window suppression, on-call resolution and alert grouping."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

import sqlalchemy as sa
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.alert import Alert, AlertStatus
from app.models.ops import MaintenanceWindow, OnCallSchedule

ACTIVE = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED, AlertStatus.ESCALATED)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def active_window(session: AsyncSession, client_id, asset_id, at: Optional[datetime] = None) -> Optional[MaintenanceWindow]:
    """The maintenance window covering this client/asset at ``at``, if any."""
    at = at or _now()
    stmt = select(MaintenanceWindow).where(
        MaintenanceWindow.client_id == client_id,
        MaintenanceWindow.starts_at <= at,
        MaintenanceWindow.ends_at > at,
        or_(MaintenanceWindow.asset_id.is_(None), MaintenanceWindow.asset_id == asset_id),
    ).limit(1)
    return (await session.execute(stmt)).scalar_one_or_none()


def on_call(schedule: OnCallSchedule, at: Optional[datetime] = None) -> dict:
    """Primary and backup for a schedule at ``at`` (pure function)."""
    members = schedule.members or []
    if not members:
        return {"primary": None, "backup": None, "shift_ends_at": None}
    at = at or _now()
    hours = max(schedule.rotation_hours, 1)
    elapsed = max((at - schedule.starts_at).total_seconds(), 0)
    shift = int(elapsed // (hours * 3600))
    idx = shift % len(members)
    return {
        "primary": members[idx],
        "backup": members[(idx + 1) % len(members)] if len(members) > 1 else None,
        "shift_ends_at": (schedule.starts_at + timedelta(hours=hours * (shift + 1))).isoformat(),
    }


async def on_call_targets(session: AsyncSession, client_id, escalation_count: int) -> List[dict]:
    """People to page for an escalation: the primary of every active
    schedule, plus the backup from the second escalation onwards."""
    schedules = (await session.execute(select(OnCallSchedule).where(
        OnCallSchedule.client_id == client_id, OnCallSchedule.is_active.is_(True)))).scalars().all()
    out: List[dict] = []
    for s in schedules:
        oc = on_call(s)
        if oc["primary"]:
            out.append(oc["primary"])
        if escalation_count >= 1 and oc["backup"]:
            out.append(oc["backup"])
    return out


async def group_leader(session: AsyncSession, alert: Alert) -> Optional[Alert]:
    """An earlier active alert for the same asset and category inside the
    grouping window. When one exists, this alert is a duplicate and should
    not notify again."""
    if not alert.category_key:
        return None
    window = timedelta(minutes=get_settings().alert_group_window_minutes)
    stmt = select(Alert).where(
        Alert.id != alert.id,
        Alert.asset_id == alert.asset_id,
        Alert.category_key == alert.category_key,
        Alert.status.in_(ACTIVE),
        Alert.created_at <= alert.created_at,
        Alert.created_at >= alert.created_at - window,
        Alert.escalation_count > 0,
    ).order_by(Alert.created_at).limit(1)
    return (await session.execute(stmt)).scalar_one_or_none()


_RANK = {"critical": 0, "warning": 1, "informational": 2}


def _worst(severities) -> str:
    vals = [getattr(s, "value", s) for s in severities]
    return min(vals, key=lambda v: _RANK.get(v, 9))


async def list_groups(session: AsyncSession, client_id=None) -> List[dict]:
    """Correlated view of active alerts: one row per asset and category."""
    stmt = select(
        Alert.client_id, Alert.asset_id, Alert.category_key,
        func.count().label("count"),
        func.array_agg(sa.cast(Alert.severity, sa.Text)).label("severities"),
        func.min(Alert.created_at).label("first_seen"),
        func.max(Alert.created_at).label("last_seen"),
        func.array_agg(Alert.id).label("alert_ids"),
    ).where(Alert.status.in_(ACTIVE)).group_by(Alert.client_id, Alert.asset_id, Alert.category_key)
    if client_id:
        stmt = stmt.where(Alert.client_id == client_id)
    rows = (await session.execute(stmt.order_by(func.max(Alert.created_at).desc()))).all()
    return [{
        "client_id": str(r.client_id), "asset_id": str(r.asset_id),
        "category_key": r.category_key or "uncategorised", "count": r.count,
        "severity": _worst(r.severities),
        "first_seen": r.first_seen.isoformat(), "last_seen": r.last_seen.isoformat(),
        "alert_ids": [str(i) for i in r.alert_ids],
    } for r in rows]
