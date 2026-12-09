"""Automatic collection endpoints. They do not accept a user session.

Authentication is an enrolment token or the asset credential issued from it.
HTTPS is required in production. Tokens are never written to the log.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime

import redis.asyncio as redis
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db, get_metrics_db
from app.services import collect_ingest as ingest
from app.services import live_ingest
from app.services.collect_ingest import CollectError
from app.services.install_scripts import (
    aix_install, aix_uninstall, linux_install, linux_uninstall, windows_install, windows_uninstall,
)
from services.shared import rls
from services.shared.collection import AUTOMATED_MODES

logger = logging.getLogger("baseline.collect")
router = APIRouter(prefix="/collect", tags=["collection"])

_HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,253}$")
_MACHINE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
_METRIC = re.compile(r"^[a-z][a-z0-9._]{0,31}$")


class EnrolBody(BaseModel):
    hostname: str
    machine_id: str
    mode: str
    os: str
    agent_version: str = "1.0.0"
    os_version: str | None = None

    @field_validator("hostname")
    @classmethod
    def host_ok(cls, value: str) -> str:
        if not _HOST.match(value or ""):
            raise ValueError("Hostname contains characters that are not allowed.")
        return value

    @field_validator("machine_id")
    @classmethod
    def machine_ok(cls, value: str) -> str:
        if not _MACHINE.match(value or ""):
            raise ValueError("Machine id contains characters that are not allowed.")
        return value

    @field_validator("mode")
    @classmethod
    def mode_ok(cls, value: str) -> str:
        if value not in AUTOMATED_MODES:
            raise ValueError("Mode must be scheduled or always_on.")
        return value

    @field_validator("os")
    @classmethod
    def os_ok(cls, value: str) -> str:
        if value not in ("linux", "windows", "aix", "vios"):
            raise ValueError("OS must be linux, windows, aix, or vios.")
        return value

    @field_validator("agent_version")
    @classmethod
    def version_ok(cls, value: str) -> str:
        return (value or "1.0.0")[:32]

    @field_validator("os_version")
    @classmethod
    def osv_ok(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value[:255]


class MetricPoint(BaseModel):
    name: str
    value: float
    unit: str | None = Field(default=None, max_length=16)
    time: datetime

    @field_validator("name")
    @classmethod
    def name_ok(cls, value: str) -> str:
        if not _METRIC.match(value or ""):
            raise ValueError("Metric name is not allowed.")
        return value


class MetricsBody(BaseModel):
    version: str = Field(default="1.0.0", max_length=32)
    heartbeat: bool = True
    points: list[MetricPoint] = Field(default_factory=list, max_length=40)


def _https(request: Request) -> None:
    if settings.environment != "production":
        return
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").split(",")[0].strip().lower()
    if proto != "https":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Automatic collection accepts HTTPS only.")


def _fail(exc: CollectError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


async def _limit(kind: str, identity: str, limit: int, window: int) -> None:
    client = redis.Redis(
        host=settings.redis_host, port=settings.redis_port, db=settings.redis_db,
        password=settings.redis_password or None, decode_responses=True,
    )
    try:
        key = f"collect:{kind}:{identity}"
        count = await client.incr(key)
        if count == 1:
            await client.expire(key, window)
        if count > limit:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many collection requests. Wait and try again.")
    finally:
        await client.aclose()


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for") or ""
    return (forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown"))[:64]


@router.post("/enrol", status_code=status.HTTP_201_CREATED)
async def enrol(body: EnrolBody, request: Request, db: AsyncSession = Depends(get_db),
                x_enrolment_token: str | None = Header(default=None, alias="X-Enrolment-Token")) -> dict:
    _https(request)
    rls.set_system_request()
    await _limit("enrol", _client_ip(request), settings.collection_enrol_per_minute, 60)
    try:
        client_id = await ingest.client_for_enrolment_token(db, x_enrolment_token)
        return await ingest.enrol(
            db, client_id=client_id, hostname=body.hostname, machine_id=body.machine_id,
            requested=body.mode, os_name=body.os, agent_version=body.agent_version, os_version=body.os_version,
        )
    except CollectError as exc:
        raise _fail(exc) from exc


@router.post("/report")
async def report(request: Request, db: AsyncSession = Depends(get_db),
                 x_asset_credential: str | None = Header(default=None, alias="X-Asset-Credential")) -> dict:
    _https(request)
    rls.set_system_request()
    try:
        agent = await ingest.agent_for_credential(db, x_asset_credential)
    except CollectError as exc:
        raise _fail(exc) from exc
    if agent["mode"] != "scheduled":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This asset is not set to a scheduled report.")
    await _limit("report", agent["asset_id"], settings.collection_report_per_hour, 3600)
    payload, filename = await _read_report(request, agent)
    try:
        await ingest.touch(db, agent, request.headers.get("x-agent-version") or "")
        graded = await ingest.grade_bytes(db, agent=agent, filename=filename, payload=payload)
    except CollectError as exc:
        raise _fail(exc) from exc
    except Exception as exc:
        logger.warning("report grade failed for asset %s: %s", agent["asset_id"], type(exc).__name__)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The report could not be graded.") from exc
    await db.commit()
    return graded


@router.post("/metrics")
async def metrics(body: MetricsBody, request: Request, db: AsyncSession = Depends(get_db),
                  x_asset_credential: str | None = Header(default=None, alias="X-Asset-Credential")) -> dict:
    _https(request)
    rls.set_system_request()
    try:
        agent = await ingest.agent_for_credential(db, x_asset_credential)
    except CollectError as exc:
        raise _fail(exc) from exc
    if agent["mode"] != "always_on":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This asset is not set to an always-on agent.")
    await _limit("metrics", agent["asset_id"], settings.collection_metrics_per_minute, 60)
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > settings.collection_metrics_max_bytes:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="The metric payload is too large.")
    try:
        points = ingest.finite_points([point.model_dump() for point in body.points])
    except CollectError as exc:
        raise _fail(exc) from exc
    await ingest.touch(db, agent, body.version)
    stored = await ingest.store_samples(db, agent, points)
    graded = False
    if points and ingest.due_for_grade(agent):
        import json
        document = ingest.snapshot_document(agent, points)
        raw = json.dumps(document).encode()
        stamp = datetime.now().strftime("%Y%m%dT%H%M%SZ")
        try:
            await ingest.grade_bytes(db, agent=agent, filename=f"{agent['machine_id']}-{stamp}.json", payload=raw)
            graded = True
        except Exception as exc:
            logger.warning("cadence grade skipped for %s: %s", agent["asset_id"], type(exc).__name__)
    await db.commit()
    return {
        "stored": stored, "heartbeat": body.heartbeat, "graded": graded,
        **ingest.live_flags(agent["settings"], agent["mode"], agent.get("live_mode") or "inherit"),
    }


@router.post("/live")
async def live(request: Request, db: AsyncSession = Depends(get_db),
               metrics_db: AsyncSession = Depends(get_metrics_db),
               x_asset_credential: str | None = Header(default=None, alias="X-Asset-Credential")) -> dict:
    _https(request)
    rls.set_system_request()
    try:
        agent = await ingest.agent_for_credential(db, x_asset_credential)
    except CollectError as exc:
        raise _fail(exc) from exc
    flags = ingest.live_flags(agent["settings"], agent["mode"], agent.get("live_mode") or "inherit")
    if agent["mode"] != "always_on":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This asset is not set to an always-on agent.")
    if not flags["live_enabled"]:
        await ingest.touch(db, agent, request.headers.get("x-agent-version") or "")
        await db.commit()
        return {"stored": 0, "processes": 0, **flags}
    await _limit("live", agent["asset_id"], settings.collection_metrics_per_minute, 60)
    raw = await request.body()
    try:
        samples = live_ingest.decode_live_body(raw, request.headers.get("content-encoding"))
        stored = await live_ingest.store_live_batch(
            metrics_db, asset_id=agent["asset_id"], client_id=agent["client_id"], samples=samples,
        )
    except CollectError as exc:
        raise _fail(exc) from exc
    await ingest.touch(db, agent, request.headers.get("x-agent-version") or "")
    await metrics_db.commit()
    await db.commit()
    return {"stored": stored["metrics"], "processes": stored["processes"], **flags}


@router.get("/package")
async def package(request: Request, db: AsyncSession = Depends(get_db),
                  os_name: str = Query("linux", alias="os"),
                  x_asset_credential: str | None = Header(default=None, alias="X-Asset-Credential")) -> Response:
    _https(request)
    rls.set_system_request()
    if os_name not in ("linux", "windows"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="OS must be linux or windows.")
    try:
        agent = await ingest.agent_for_credential(db, x_asset_credential)
        data, filename = await ingest.script_package(db, agent["client_id"], os_name)
    except CollectError as exc:
        raise _fail(exc) from exc
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/install/{platform}")
async def install(platform: str, request: Request, mode: str = Query(...),
                  db: AsyncSession = Depends(get_db),
                  x_enrolment_token: str | None = Header(default=None, alias="X-Enrolment-Token")) -> Response:
    _https(request)
    rls.set_system_request()
    if platform not in ("linux", "windows", "aix", "vios") or mode not in AUTOMATED_MODES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="That install target does not exist.")
    insecure = request.query_params.get("insecure") == "1" and settings.environment != "production"
    origin = _public_origin(request)
    try:
        client_id = await ingest.client_for_enrolment_token(db, x_enrolment_token)
        if not await ingest.mode_enabled(db, client_id, mode):
            raise CollectError(403, "That automatic collection mode is not enabled for this client.")
        await db.commit()
        if platform == "linux":
            script = linux_install(origin, x_enrolment_token or "", mode, insecure=insecure)
        elif platform == "windows":
            script = windows_install(origin, x_enrolment_token or "", mode, insecure=insecure)
        else:
            script = aix_install(origin, x_enrolment_token or "", mode, insecure=insecure, vios=platform == "vios")
    except CollectError as exc:
        raise _fail(exc) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The agent file is missing on the server.",
        ) from exc
    media = "text/plain" if platform == "windows" else "text/x-shellscript"
    return Response(content=script, media_type=media)


@router.get("/uninstall/{platform}")
async def uninstall(platform: str, request: Request) -> Response:
    _https(request)
    if platform == "linux":
        return Response(content=linux_uninstall(), media_type="text/x-shellscript")
    if platform == "windows":
        return Response(content=windows_uninstall(), media_type="text/plain")
    if platform in ("aix", "vios"):
        return Response(content=aix_uninstall(), media_type="text/x-shellscript")
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="That uninstall target does not exist.")


def _public_origin(request: Request) -> str:
    origin = (getattr(settings, "public_origin", "") or "").rstrip("/")
    if not origin.startswith("https://"):
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
        origin = f"{proto}://{host}".rstrip("/")
    if settings.environment == "production" and not origin.startswith("https://"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Automatic collection accepts HTTPS only.")
    return origin


async def _read_report(request: Request, agent: dict) -> tuple[bytes, str]:
    limit = settings.collection_report_max_mb * 1024 * 1024
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Attach the report as the file field.")
        data = await upload.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="The report is larger than the collection limit.")
        if not data:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The report is empty.")
        return data, ingest.report_filename(agent, getattr(upload, "filename", None))
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="The report is larger than the collection limit.")
    data = await request.body()
    if len(data) > limit:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="The report is larger than the collection limit.")
    if not data:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The report is empty.")
    return data, ingest.report_filename(agent, None)
