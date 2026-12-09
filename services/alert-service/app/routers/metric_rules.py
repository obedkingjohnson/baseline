"""Metric alert rules, silences and history."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.services.metric_worker import acknowledge_state
from services.shared.auth_deps import CurrentUser, make_auth_dependencies

router = APIRouter()
get_current_user, require_roles, _scope, _filter = make_auth_dependencies(get_settings())
writers = require_roles("PLATFORM_ADMIN", "CLIENT_ADMIN", "OPERATOR")

SCOPES = {"all", "client", "asset"}
KINDS = {"threshold", "rate", "offline"}
OPERATORS = {"gt", "gte", "lt", "lte", "eq"}
SEVERITIES = {"critical", "warning", "informational"}
CHANNELS = {"email", "teams", "slack", "webhook", "sms"}


class RuleBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    enabled: bool = True
    scope: str
    client_id: str | None = None
    asset_id: str | None = None
    kind: str
    metric: str = Field(min_length=1, max_length=128)
    series_key: str = ""
    operator: str = "gt"
    threshold: float | None = None
    duration_seconds: int = Field(ge=0, le=86400)
    severity: str = "warning"
    channels: list[str] = Field(default_factory=list)
    teams_webhook_url: str | None = None
    slack_webhook_url: str | None = None
    webhook_url: str | None = None


class SilenceBody(BaseModel):
    rule_id: str | None = None
    client_id: str | None = None
    asset_id: str | None = None
    starts_at: datetime
    ends_at: datetime
    reason: str | None = Field(default=None, max_length=500)


def _own(user: CurrentUser, client_id: str | None) -> str | None:
    if user.is_unrestricted:
        return client_id
    if not user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No client has been assigned to this account.")
    if client_id and client_id != user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only manage rules for your own client.")
    return user.client_id


def _check(body: RuleBody, user: CurrentUser) -> RuleBody:
    if body.scope not in SCOPES or body.kind not in KINDS or body.operator not in OPERATORS or body.severity not in SEVERITIES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="That rule is not valid.")
    if any(channel not in CHANNELS for channel in body.channels):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose email, Teams, Slack, webhook, or SMS.")
    if body.kind != "offline" and body.threshold is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A threshold is required.")
    if body.scope == "all" and not user.is_unrestricted:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only a platform administrator can target every asset.")
    if body.scope == "client" and not body.client_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a client.")
    if body.scope == "asset" and not body.asset_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose an asset.")
    body.client_id = _own(user, body.client_id)
    if body.scope != "all" and not body.client_id and user.is_unrestricted and body.scope == "client":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a client.")
    return body


def _iso(value):
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


@router.get("/metric-rules")
async def list_rules(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    params: dict = {}
    where = ""
    if not user.is_unrestricted:
        where = " WHERE client_id = CAST(:cid AS uuid)"
        params["cid"] = user.client_id
    rows = (await db.execute(text(f"SELECT * FROM metric_alert_rules{where} ORDER BY name"), params)).mappings().all()
    return {"rules": [_rule(row) for row in rows]}


@router.post("/metric-rules", status_code=status.HTTP_201_CREATED)
async def create_rule(body: RuleBody, user: CurrentUser = Depends(writers), db: AsyncSession = Depends(get_db)) -> dict:
    body = _check(body, user)
    rule_id = uuid.uuid4()
    await db.execute(text("""
        INSERT INTO metric_alert_rules (
            id, name, enabled, scope, client_id, asset_id, kind, metric, series_key, operator, threshold,
            duration_seconds, severity, channels, teams_webhook_url, slack_webhook_url, webhook_url, created_at, updated_at
        ) VALUES (
            :id, :name, :enabled, :scope, CAST(:client AS uuid), CAST(:asset AS uuid), :kind, :metric, :series,
            :operator, :threshold, :duration, :severity, :channels, :teams, :slack, :webhook, now(), now()
        )
    """), _params(rule_id, body))
    await db.commit()
    return {"id": str(rule_id)}


@router.put("/metric-rules/{rule_id}")
async def update_rule(rule_id: str, body: RuleBody, user: CurrentUser = Depends(writers),
                      db: AsyncSession = Depends(get_db)) -> dict:
    current = await _one(db, rule_id)
    if current is None or (not user.is_unrestricted and str(current["client_id"] or "") != (user.client_id or "")):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found.")
    body = _check(body, user)
    await db.execute(text("""
        UPDATE metric_alert_rules SET
            name = :name, enabled = :enabled, scope = :scope, client_id = CAST(:client AS uuid),
            asset_id = CAST(:asset AS uuid), kind = :kind, metric = :metric, series_key = :series,
            operator = :operator, threshold = :threshold, duration_seconds = :duration, severity = :severity,
            channels = :channels, teams_webhook_url = :teams, slack_webhook_url = :slack, webhook_url = :webhook,
            updated_at = now()
        WHERE id = CAST(:id AS uuid)
    """), _params(rule_id, body))
    await db.commit()
    return {"id": rule_id}


@router.delete("/metric-rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(rule_id: str, user: CurrentUser = Depends(writers), db: AsyncSession = Depends(get_db)) -> None:
    current = await _one(db, rule_id)
    if current is None or (not user.is_unrestricted and str(current["client_id"] or "") != (user.client_id or "")):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found.")
    await db.execute(text("DELETE FROM metric_alert_rules WHERE id = CAST(:id AS uuid)"), {"id": rule_id})
    await db.commit()


@router.get("/metric-states")
async def list_states(state: str | None = Query(default=None),
                      user: CurrentUser = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)) -> dict:
    clauses = []
    params: dict = {}
    if not user.is_unrestricted:
        clauses.append("client_id = CAST(:cid AS uuid)")
        params["cid"] = user.client_id
    if state in ("firing", "resolved"):
        clauses.append("state = :state")
        params["state"] = state
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = (await db.execute(text(
        "SELECT * FROM metric_alert_states" + where + " ORDER BY fired_at DESC LIMIT 500"
    ), params)).mappings().all()
    return {"states": [_state(row) for row in rows]}


@router.post("/metric-states/{state_id}/ack")
async def ack_state(state_id: str, user: CurrentUser = Depends(writers), db: AsyncSession = Depends(get_db)) -> dict:
    current = (await db.execute(text(
        "SELECT client_id::text AS client_id FROM metric_alert_states WHERE id = CAST(:id AS uuid)"
    ), {"id": state_id})).mappings().first()
    if current is None or (not user.is_unrestricted and current["client_id"] != user.client_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    result = await acknowledge_state(db, state_id, user.id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    return result


@router.get("/metric-silences")
async def list_silences(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    params: dict = {}
    where = ""
    if not user.is_unrestricted:
        where = " WHERE client_id = CAST(:cid AS uuid)"
        params["cid"] = user.client_id
    rows = (await db.execute(text(f"SELECT * FROM metric_silences{where} ORDER BY starts_at DESC"), params)).mappings().all()
    return {"silences": [_silence(row) for row in rows]}


@router.post("/metric-silences", status_code=status.HTTP_201_CREATED)
async def create_silence(body: SilenceBody, user: CurrentUser = Depends(writers),
                         db: AsyncSession = Depends(get_db)) -> dict:
    if body.ends_at <= body.starts_at:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The end has to be after the start.")
    if body.starts_at.tzinfo is None or body.ends_at.tzinfo is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Use a timezone on the start and end.")
    client_id = _own(user, body.client_id)
    silence_id = uuid.uuid4()
    await db.execute(text("""
        INSERT INTO metric_silences (id, rule_id, client_id, asset_id, starts_at, ends_at, reason, created_by, created_at, updated_at)
        VALUES (:id, CAST(:rule AS uuid), CAST(:client AS uuid), CAST(:asset AS uuid), :starts, :ends, :reason, CAST(:user AS uuid), now(), now())
    """), {
        "id": silence_id, "rule": body.rule_id, "client": client_id, "asset": body.asset_id,
        "starts": body.starts_at, "ends": body.ends_at, "reason": body.reason, "user": user.id,
    })
    await db.commit()
    return {"id": str(silence_id)}


@router.delete("/metric-silences/{silence_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_silence(silence_id: str, user: CurrentUser = Depends(writers), db: AsyncSession = Depends(get_db)) -> None:
    current = (await db.execute(text(
        "SELECT client_id::text AS client_id FROM metric_silences WHERE id = CAST(:id AS uuid)"
    ), {"id": silence_id})).mappings().first()
    if current is None or (not user.is_unrestricted and current["client_id"] != user.client_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Silence not found.")
    await db.execute(text("DELETE FROM metric_silences WHERE id = CAST(:id AS uuid)"), {"id": silence_id})
    await db.commit()


def _params(rule_id, body: RuleBody) -> dict:
    return {
        "id": rule_id, "name": body.name, "enabled": body.enabled, "scope": body.scope,
        "client": body.client_id, "asset": body.asset_id, "kind": body.kind, "metric": body.metric,
        "series": body.series_key or "", "operator": body.operator, "threshold": body.threshold,
        "duration": body.duration_seconds, "severity": body.severity, "channels": body.channels,
        "teams": body.teams_webhook_url, "slack": body.slack_webhook_url, "webhook": body.webhook_url,
    }


async def _one(db: AsyncSession, rule_id: str):
    return (await db.execute(text(
        "SELECT id, client_id::text AS client_id FROM metric_alert_rules WHERE id = CAST(:id AS uuid)"
    ), {"id": rule_id})).mappings().first()


def _rule(row) -> dict:
    return {
        "id": str(row["id"]), "name": row["name"], "enabled": row["enabled"], "scope": row["scope"],
        "client_id": str(row["client_id"]) if row["client_id"] else None,
        "asset_id": str(row["asset_id"]) if row["asset_id"] else None,
        "kind": row["kind"], "metric": row["metric"], "series_key": row["series_key"],
        "operator": row["operator"], "threshold": row["threshold"],
        "duration_seconds": row["duration_seconds"], "severity": row["severity"],
        "channels": list(row["channels"] or []),
        "teams_webhook_url": row["teams_webhook_url"], "slack_webhook_url": row["slack_webhook_url"],
        "webhook_url": row["webhook_url"],
    }


def _state(row) -> dict:
    return {
        "id": str(row["id"]), "rule_id": str(row["rule_id"]), "asset_id": str(row["asset_id"]),
        "client_id": str(row["client_id"]), "series_key": row["series_key"], "state": row["state"],
        "alert_id": str(row["alert_id"]) if row["alert_id"] else None,
        "last_value": row["last_value"], "fired_at": _iso(row["fired_at"]),
        "resolved_at": _iso(row["resolved_at"]), "acked_at": _iso(row["acked_at"]),
        "hostname": row["hostname"],
    }


def _silence(row) -> dict:
    return {
        "id": str(row["id"]),
        "rule_id": str(row["rule_id"]) if row["rule_id"] else None,
        "client_id": str(row["client_id"]) if row["client_id"] else None,
        "asset_id": str(row["asset_id"]) if row["asset_id"] else None,
        "starts_at": _iso(row["starts_at"]), "ends_at": _iso(row["ends_at"]), "reason": row["reason"],
    }
