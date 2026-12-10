"""Discovery, synthetic checks, logs, remote write, OTLP and a Prometheus query API."""

from __future__ import annotations

import hmac
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_metadata_session, get_metrics_session
from app.services import discovery as disc
from app.services.checks import KINDS, run_check
from app.services.wire import (
    apply_promql, decode_otlp_json, decode_remote_write, parse_promql, series_key, snappy_decompress,
)
from services.shared import rls
from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from services.shared.live_schema import rows_json

router = APIRouter(tags=["integrations"])
get_current_user, require_roles, _scope, _filter = make_auth_dependencies(settings)
writers = require_roles("PLATFORM_ADMIN", "CLIENT_ADMIN", "OPERATOR")


class DiscoverBody(BaseModel):
    client_id: str
    cidr: str
    ports: list[int] = Field(default_factory=list)


class AgentDiscoverBody(BaseModel):
    client_id: str
    address: str
    hostname: str | None = None
    services: list[dict] = Field(default_factory=list)


class ApproveBody(BaseModel):
    hostname: str = Field(min_length=1, max_length=255)


class CheckBody(BaseModel):
    client_id: str
    name: str = Field(min_length=1, max_length=120)
    kind: str
    target: str = Field(min_length=1, max_length=512)
    asset_id: str | None = None
    interval_seconds: int = 60


class LogBody(BaseModel):
    client_id: str
    asset_id: str | None = None
    source: str = "system"
    severity: str = "info"
    message: str = Field(min_length=1, max_length=4000)
    time: datetime | None = None


def _client(user: CurrentUser, requested: str) -> str:
    if user.is_unrestricted:
        return requested
    if requested != user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only manage your own client.")
    return user.client_id or requested


def _token_ok(header: str | None) -> bool:
    expected = os.getenv("REMOTE_WRITE_TOKEN", "")
    if not expected or not header:
        return False
    offered = header.removeprefix("Bearer ").strip()
    return hmac.compare_digest(offered, expected)


@router.post("/live/discovery")
async def discover(body: DiscoverBody, user: CurrentUser = Depends(writers),
                   db: AsyncSession = Depends(get_metadata_session)) -> dict:
    client_id = _client(user, body.client_id)
    try:
        hosts = disc.hosts_for(body.cidr)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    ports = body.ports or None
    found = 0
    for address in hosts:
        services = disc.probe(address, ports)
        if not services:
            continue
        found += 1
        await _upsert_host(db, client_id, address, None, "network", services)
    await db.commit()
    return {"scanned": len(hosts), "found": found}


@router.post("/live/discovery/agent")
async def discover_agent(body: AgentDiscoverBody, user: CurrentUser = Depends(writers),
                         db: AsyncSession = Depends(get_metadata_session)) -> dict:
    client_id = _client(user, body.client_id)
    services = disc.services_from_agent({"services": body.services})
    await _upsert_host(db, client_id, body.address, body.hostname, "agent", services)
    await db.commit()
    return {"stored": 1, "services": len(services)}


@router.get("/live/discovery")
async def list_discovered(user: CurrentUser = Depends(get_current_user),
                          db: AsyncSession = Depends(get_metadata_session)) -> dict:
    clause, params = _scope_sql(user)
    rows = (await db.execute(text(
        f"SELECT * FROM discovered_hosts WHERE {clause} ORDER BY last_seen DESC LIMIT 200"
    ), params)).mappings().all()
    return {"hosts": [_host(row) for row in rows]}


@router.post("/live/discovery/{host_id}/approve")
async def approve(host_id: str, body: ApproveBody, user: CurrentUser = Depends(writers),
                  db: AsyncSession = Depends(get_metadata_session)) -> dict:
    row = await _host_row(db, host_id, user)
    asset_id = str(uuid.uuid4())
    await db.execute(text("""
        INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at)
        VALUES (CAST(:id AS uuid), CAST(:client AS uuid), :name, 'UNKNOWN', now(), now())
    """), {"id": asset_id, "client": str(row["client_id"]), "name": body.hostname})
    await db.execute(text("""
        UPDATE discovered_hosts SET status = 'approved', asset_id = CAST(:asset AS uuid), hostname = :name
        WHERE id = CAST(:id AS uuid)
    """), {"asset": asset_id, "name": body.hostname, "id": host_id})
    await db.commit()
    return {"asset_id": asset_id}


@router.post("/live/checks", status_code=status.HTTP_201_CREATED)
async def create_check(body: CheckBody, user: CurrentUser = Depends(writers),
                       db: AsyncSession = Depends(get_metadata_session)) -> dict:
    if body.kind not in KINDS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="That check is not supported.")
    client_id = _client(user, body.client_id)
    check_id = str(uuid.uuid4())
    await db.execute(text("""
        INSERT INTO synthetic_checks (id, client_id, asset_id, name, kind, target, interval_seconds, enabled, options, created_at)
        VALUES (CAST(:id AS uuid), CAST(:client AS uuid), CAST(:asset AS uuid), :name, :kind, :target, :interval, true, '{}'::jsonb, now())
    """), {"id": check_id, "client": client_id, "asset": body.asset_id, "name": body.name,
           "kind": body.kind, "target": body.target, "interval": body.interval_seconds})
    await db.commit()
    return {"id": check_id}


@router.get("/live/checks")
async def list_checks(user: CurrentUser = Depends(get_current_user),
                      db: AsyncSession = Depends(get_metadata_session)) -> dict:
    clause, params = _scope_sql(user)
    rows = (await db.execute(text(f"SELECT * FROM synthetic_checks WHERE {clause} ORDER BY name"), params)).mappings().all()
    return {"checks": [_check(row) for row in rows]}


@router.post("/live/checks/{check_id}/run")
async def run_one(check_id: str, user: CurrentUser = Depends(writers),
                  db: AsyncSession = Depends(get_metadata_session)) -> dict:
    row = (await db.execute(text("SELECT * FROM synthetic_checks WHERE id = CAST(:id AS uuid)"), {"id": check_id})).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Check not found.")
    _client(user, str(row["client_id"]))
    result = run_check(row["kind"], row["target"], row["options"] if isinstance(row["options"], dict) else {})
    await db.execute(text("""
        INSERT INTO check_results (id, check_id, client_id, ok, message, latency_ms, checked_at)
        VALUES (:id, CAST(:check AS uuid), CAST(:client AS uuid), :ok, :message, :latency, now())
    """), {"id": uuid.uuid4(), "check": check_id, "client": str(row["client_id"]),
           "ok": result["ok"], "message": result["message"], "latency": result["latency_ms"]})
    await db.commit()
    return result


@router.post("/live/logs", status_code=status.HTTP_201_CREATED)
async def write_log(body: LogBody, user: CurrentUser = Depends(writers),
                    db: AsyncSession = Depends(get_metadata_session)) -> dict:
    client_id = _client(user, body.client_id)
    await db.execute(text("""
        INSERT INTO live_logs (time, client_id, asset_id, source, severity, message)
        VALUES (:time, CAST(:client AS uuid), CAST(:asset AS uuid), :source, :severity, :message)
    """), {"time": body.time or datetime.now(timezone.utc), "client": client_id, "asset": body.asset_id,
           "source": body.source[:64], "severity": body.severity[:16], "message": body.message})
    await db.commit()
    return {"stored": 1}


@router.get("/live/logs")
async def search_logs(q: str = "", asset_id: str | None = None, user: CurrentUser = Depends(get_current_user),
                      db: AsyncSession = Depends(get_metadata_session)) -> dict:
    clause, params = _scope_sql(user)
    if q:
        clause += " AND message ILIKE :q"
        params["q"] = f"%{q[:200]}%"
    if asset_id:
        clause += " AND asset_id = CAST(:asset AS uuid)"
        params["asset"] = asset_id
    rows = (await db.execute(text(
        f"SELECT * FROM live_logs WHERE {clause} ORDER BY time DESC LIMIT 200"
    ), params)).mappings().all()
    return {"logs": [{
        "time": row["time"].isoformat(), "source": row["source"], "severity": row["severity"],
        "message": row["message"], "asset_id": str(row["asset_id"]) if row["asset_id"] else None,
    } for row in rows]}


@router.post("/live/write")
async def remote_write(request: Request, db: AsyncSession = Depends(get_metrics_session),
                       meta: AsyncSession = Depends(get_metadata_session),
                       authorization: str | None = Header(default=None),
                       x_asset_id: str | None = Header(default=None, alias="X-Asset-Id")) -> dict:
    if not _token_ok(authorization):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Remote write is not authorized.")
    if not x_asset_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="X-Asset-Id is required.")
    rls.set_system_request()
    await _map_asset(meta, db, x_asset_id)
    raw = await request.body()
    try:
        if request.headers.get("content-encoding", "").lower() == "snappy":
            raw = snappy_decompress(raw)
        samples = decode_remote_write(raw)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    stored = await _store_samples(db, x_asset_id, samples)
    await db.commit()
    return {"stored": stored}


@router.post("/live/otlp/v1/metrics")
async def otlp_metrics(request: Request, db: AsyncSession = Depends(get_metrics_session),
                       meta: AsyncSession = Depends(get_metadata_session),
                       authorization: str | None = Header(default=None),
                       x_asset_id: str | None = Header(default=None, alias="X-Asset-Id")) -> dict:
    if not _token_ok(authorization):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OTLP is not authorized.")
    if not x_asset_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="X-Asset-Id is required.")
    rls.set_system_request()
    await _map_asset(meta, db, x_asset_id)
    try:
        samples = decode_otlp_json(await request.body())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    stored = await _store_samples(db, x_asset_id, samples)
    await db.commit()
    return {"stored": stored}


prom = APIRouter(prefix="/prom/api/v1", tags=["prometheus"])


@prom.get("/query")
async def prom_query(query: str = Query(...), time: str | None = None,
                     user: CurrentUser = Depends(get_current_user),
                     db: AsyncSession = Depends(get_metrics_session)) -> JSONResponse:
    del time
    return JSONResponse(_prom_response(await _prom_points(db, user, query, datetime.now(timezone.utc))))


@prom.get("/query_range")
async def prom_range(query: str = Query(...), start: str | None = None, end: str | None = None, step: str | None = None,
                     user: CurrentUser = Depends(get_current_user),
                     db: AsyncSession = Depends(get_metrics_session)) -> JSONResponse:
    del step
    moment = _parse_time(end) if end else datetime.now(timezone.utc)
    _parse_time(start) if start else None
    payload = await _prom_points(db, user, query, moment)
    payload["data"]["resultType"] = "matrix"
    return JSONResponse(payload)


async def _prom_points(db, user, expression: str, moment: datetime) -> dict:
    try:
        parsed = parse_promql(expression)
    except ValueError as exc:
        return {"status": "error", "errorType": "bad_data", "error": str(exc)}
    since = moment - timedelta(seconds=parsed["window"] or 3600)
    rows = (await db.execute(text("""
        SELECT asset_id::text AS asset_id, series_key, time, value FROM live_samples_v
        WHERE metric = :metric AND time >= :since AND time <= :moment
        ORDER BY time ASC LIMIT 5000
    """), {"metric": parsed["name"].replace("_", ".") if "." not in parsed["name"] else parsed["name"],
           "since": since, "moment": moment})).mappings().all()
    # live_samples_v already limits rows to the caller's tenant.
    grouped: dict[tuple, list] = {}
    for row in rows:
        grouped.setdefault((row["asset_id"], row["series_key"] or ""), []).append((row["time"], float(row["value"])))
    result = []
    for (asset_id, series), points in grouped.items():
        reduced = apply_promql(parsed, points, moment)
        if not reduced:
            continue
        labels = {"__name__": parsed["name"], "asset": asset_id}
        if series:
            labels["series"] = series
        result.append({"metric": labels, "values": [[int(instant.timestamp()), str(value)] for instant, value in reduced]})
    return {"status": "success", "data": {"resultType": "matrix", "result": result}}


def _prom_response(payload: dict) -> dict:
    return payload


def _parse_time(value: str) -> datetime:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except ValueError:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def _map_asset(meta, db, asset_id: str) -> None:
    """Record the asset's tenant so the write function can check it.

    Remote write and OTLP authenticate with a shared token, not a user, so
    the owning client comes from the metadata database.
    """
    from uuid import UUID

    from app.services.asset_tenancy import ensure_mapping, owner_of

    try:
        asset = UUID(asset_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="X-Asset-Id is not a valid id.") from exc
    owner = await owner_of(meta, asset)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    await ensure_mapping(db, asset, owner, system=True)


async def _store_samples(db, asset_id: str, samples: list[dict]) -> int:
    rows = [{
        "time": sample["time"], "metric": sample["name"][:128],
        "series": series_key(sample.get("labels") or {}), "value": sample["value"], "unit": None,
    } for sample in samples[:5000]]
    if not rows:
        return 0
    # The write function refuses an asset outside the caller's tenant, or one
    # that has no tenant mapping yet.
    try:
        await db.execute(text("SELECT public.baseline_write_live_samples(CAST(:asset AS uuid), CAST(:rows AS jsonb))"),
                         {"asset": asset_id, "rows": rows_json(rows)})
    except DBAPIError as exc:
        await db.rollback()
        if "42501" in str(getattr(exc.orig, "sqlstate", "")) or "not in this tenant" in str(exc):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                detail="That asset does not accept live samples here.") from exc
        raise
    return len(rows)


async def _upsert_host(db, client_id, address, hostname, source, services) -> None:
    await db.execute(text("""
        INSERT INTO discovered_hosts (id, client_id, address, hostname, source, status, services, first_seen, last_seen)
        VALUES (:id, CAST(:client AS uuid), :address, :hostname, :source, 'pending', CAST(:services AS jsonb), now(), now())
        ON CONFLICT (client_id, address) DO UPDATE SET
            services = EXCLUDED.services, last_seen = now(), hostname = COALESCE(EXCLUDED.hostname, discovered_hosts.hostname)
    """), {"id": uuid.uuid4(), "client": client_id, "address": address[:64], "hostname": hostname,
           "source": source, "services": json.dumps(services)})


async def _host_row(db, host_id, user):
    row = (await db.execute(text("SELECT * FROM discovered_hosts WHERE id = CAST(:id AS uuid)"), {"id": host_id})).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Host not found.")
    _client(user, str(row["client_id"]))
    return row


def _scope_sql(user: CurrentUser) -> tuple[str, dict]:
    if user.is_unrestricted:
        return "TRUE", {}
    return "client_id = CAST(:cid AS uuid)", {"cid": user.client_id}


def _host(row) -> dict:
    services = row["services"] if isinstance(row["services"], list) else json.loads(row["services"] or "[]")
    return {
        "id": str(row["id"]), "address": row["address"], "hostname": row["hostname"],
        "source": row["source"], "status": row["status"],
        "asset_id": str(row["asset_id"]) if row["asset_id"] else None, "services": services,
    }


def _check(row) -> dict:
    return {
        "id": str(row["id"]), "name": row["name"], "kind": row["kind"], "target": row["target"],
        "enabled": row["enabled"], "interval_seconds": row["interval_seconds"],
        "asset_id": str(row["asset_id"]) if row["asset_id"] else None,
    }
