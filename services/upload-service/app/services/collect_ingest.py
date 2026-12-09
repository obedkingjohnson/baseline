"""Enrol an asset and accept its automated reports or metric samples.

Manual uploads do not come through here. An asset whose effective mode is
Off is rejected even when the credential is valid.
"""

from __future__ import annotations

import hashlib
import logging
import math
import secrets
import uuid
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.output_file import OutputFileAnalysis
from app.models.upload import UploadRecord, UploadStatus
from app.services.asset_sync import sync_asset_from_analysis
from app.services.json_analysis import filename_hint, load_diagnostic_payload, parse_diagnostic_json
from app.services.rulebook_runner import grade_upload, load_config
from services.shared.collection import (
    CREDENTIAL_PREFIX,
    DEFAULT_AGENT,
    DEFAULT_GRADE,
    DEFAULT_LIVE_INTERVAL,
    DEFAULT_SCHEDULE,
    TOKEN_PREFIX,
    accepts_automation,
    clamp_live_interval,
    effective_live,
    effective_mode,
    hash_secret,
    secrets_match,
)

logger = logging.getLogger("baseline.collect")


class CollectError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def client_for_enrolment_token(session: AsyncSession, raw: str | None) -> str:
    if not raw or not raw.startswith(TOKEN_PREFIX):
        raise CollectError(401, "A valid enrolment token is required.")
    digest = hash_secret(raw)
    row = (await session.execute(text(
        "SELECT client_id::text AS client_id, revoked_at, token_hash FROM enrolment_tokens WHERE token_hash = :h"
    ), {"h": digest})).mappings().first()
    if row is None or row["revoked_at"] is not None or not secrets_match(row["token_hash"], raw):
        raise CollectError(401, "A valid enrolment token is required.")
    await session.execute(text(
        "UPDATE enrolment_tokens SET last_used_at = :now WHERE token_hash = :h"
    ), {"now": _now(), "h": digest})
    return row["client_id"]


async def _client_settings(session: AsyncSession, client_id: str) -> dict:
    row = (await session.execute(text(
        "SELECT default_mode, schedule_seconds, agent_seconds, stale_after_seconds, grade_every_seconds, "
        "live_enabled, live_interval_seconds "
        "FROM collection_client_settings WHERE client_id = CAST(:c AS uuid)"
    ), {"c": client_id})).mappings().first()
    if row is None:
        return {
            "default_mode": "off",
            "schedule_seconds": DEFAULT_SCHEDULE,
            "agent_seconds": DEFAULT_AGENT,
            "stale_after_seconds": 7200,
            "grade_every_seconds": DEFAULT_GRADE,
            "live_enabled": False,
            "live_interval_seconds": DEFAULT_LIVE_INTERVAL,
        }
    return dict(row)


async def _asset_mode(session: AsyncSession, asset_id: str) -> str:
    row = (await session.execute(text(
        "SELECT mode FROM asset_collection_settings WHERE asset_id = CAST(:a AS uuid)"
    ), {"a": asset_id})).scalar_one_or_none()
    return row or "inherit"


async def _asset_live_mode(session: AsyncSession, asset_id: str) -> str:
    row = (await session.execute(text(
        "SELECT live_mode FROM asset_collection_settings WHERE asset_id = CAST(:a AS uuid)"
    ), {"a": asset_id})).scalar_one_or_none()
    return row or "inherit"


def live_flags(settings: dict, mode: str, asset_live_mode: str) -> dict:
    enabled = mode == "always_on" and effective_live(settings.get("live_enabled"), asset_live_mode)
    return {
        "live_enabled": enabled,
        "live_interval_seconds": clamp_live_interval(settings.get("live_interval_seconds") or DEFAULT_LIVE_INTERVAL),
    }


async def mode_enabled(session: AsyncSession, client_id: str, requested: str) -> bool:
    settings = await _client_settings(session, client_id)
    if settings["default_mode"] == requested:
        return True
    rows = (await session.execute(text(
        "SELECT a.id::text AS id, COALESCE(o.mode, 'inherit') AS mode FROM assets a "
        "LEFT JOIN asset_collection_settings o ON o.asset_id = a.id "
        "WHERE a.tenant_id = CAST(:c AS uuid)"
    ), {"c": client_id})).mappings().all()
    return any(effective_mode(settings["default_mode"], row["mode"]) == requested for row in rows)


async def enrol(session: AsyncSession, *, client_id: str, hostname: str, machine_id: str,
                requested: str, os_name: str, agent_version: str, os_version: str | None) -> dict:
    settings = await _client_settings(session, client_id)
    asset = await _match_asset(session, client_id, hostname, machine_id)
    if asset is None:
        if settings["default_mode"] != requested:
            raise CollectError(403, "This client is not set to accept that automatic collection mode.")
        asset_id = await _create_asset(session, client_id, hostname, machine_id, os_name, os_version)
        asset_mode = "inherit"
    else:
        asset_id = asset["id"]
        asset_mode = await _asset_mode(session, asset_id)
        if not accepts_automation(settings["default_mode"], asset_mode, requested):
            raise CollectError(403, "This asset is not set to accept that automatic collection mode.")
    credential = await _issue_credential(
        session, asset_id=asset_id, client_id=client_id, mode=requested,
        hostname=hostname, machine_id=machine_id, agent_version=agent_version,
    )
    interval = int(settings["schedule_seconds"] if requested == "scheduled" else settings["agent_seconds"])
    await session.commit()
    logger.info("asset %s enrolled for %s", asset_id, requested)
    return {
        "asset_id": asset_id, "credential": credential, "mode": requested, "interval_seconds": interval,
        **live_flags(settings, requested, asset_mode),
    }


async def _match_asset(session: AsyncSession, client_id: str, hostname: str, machine_id: str) -> dict | None:
    by_machine = (await session.execute(text(
        "SELECT id::text AS id FROM assets WHERE tenant_id = CAST(:c AS uuid) AND machine_id = :m LIMIT 1"
    ), {"c": client_id, "m": machine_id})).mappings().first()
    if by_machine:
        return dict(by_machine)
    by_host = (await session.execute(text(
        "SELECT id::text AS id FROM assets WHERE tenant_id = CAST(:c AS uuid) AND hostname = :h "
        "AND (machine_id IS NULL OR machine_id = '') LIMIT 1"
    ), {"c": client_id, "h": hostname})).mappings().first()
    if by_host:
        await session.execute(text(
            "UPDATE assets SET machine_id = :m, updated_at = :now WHERE id = CAST(:id AS uuid)"
        ), {"m": machine_id, "id": by_host["id"], "now": _now()})
        return dict(by_host)
    return None


async def _create_asset(session: AsyncSession, client_id: str, hostname: str, machine_id: str,
                        os_name: str, os_version: str | None) -> str:
    asset_id = str(uuid.uuid4())
    system_type = "WINDOWS" if os_name == "windows" else "LINUX"
    await session.execute(text("""
        INSERT INTO assets (id, tenant_id, hostname, machine_id, status, system_type, os_version, created_at, updated_at)
        VALUES (CAST(:id AS uuid), CAST(:c AS uuid), :h, :m, 'UNKNOWN', CAST(:st AS asset_systemtypeenum), :osv, :now, :now)
    """), {
        "id": asset_id, "c": client_id, "h": hostname, "m": machine_id,
        "st": system_type, "osv": (os_version or "")[:255] or None, "now": _now(),
    })
    return asset_id


async def _issue_credential(session: AsyncSession, *, asset_id: str, client_id: str, mode: str,
                            hostname: str, machine_id: str, agent_version: str) -> str:
    raw = CREDENTIAL_PREFIX + secrets.token_urlsafe(32)
    await session.execute(text("""
        INSERT INTO asset_agents (
            id, asset_id, client_id, mode, credential_prefix, credential_hash, agent_version,
            hostname, machine_id, status, stale_alert_open, created_at, revoked_at
        ) VALUES (
            :id, CAST(:asset AS uuid), CAST(:client AS uuid), :mode, :prefix, :hash, :version,
            :host, :machine, 'enrolled', false, :now, NULL
        )
        ON CONFLICT (asset_id) DO UPDATE SET
            mode = EXCLUDED.mode,
            credential_prefix = EXCLUDED.credential_prefix,
            credential_hash = EXCLUDED.credential_hash,
            agent_version = EXCLUDED.agent_version,
            hostname = EXCLUDED.hostname,
            machine_id = EXCLUDED.machine_id,
            status = 'enrolled',
            revoked_at = NULL
    """), {
        "id": uuid.uuid4(), "asset": asset_id, "client": client_id, "mode": mode,
        "prefix": raw[:12], "hash": hash_secret(raw), "version": agent_version[:32],
        "host": hostname, "machine": machine_id, "now": _now(),
    })
    return raw


async def agent_for_credential(session: AsyncSession, raw: str | None) -> dict:
    if not raw or not raw.startswith(CREDENTIAL_PREFIX):
        raise CollectError(401, "A valid asset credential is required.")
    digest = hash_secret(raw)
    row = (await session.execute(text("""
        SELECT asset_id::text AS asset_id, client_id::text AS client_id, mode, credential_hash,
               revoked_at, last_graded_at, hostname, machine_id, stale_alert_open
        FROM asset_agents WHERE credential_hash = :h
    """), {"h": digest})).mappings().first()
    if row is None or row["revoked_at"] is not None or not secrets_match(row["credential_hash"], raw):
        raise CollectError(401, "A valid asset credential is required.")
    settings = await _client_settings(session, row["client_id"])
    asset_mode = await _asset_mode(session, row["asset_id"])
    if not accepts_automation(settings["default_mode"], asset_mode, row["mode"]):
        raise CollectError(403, "This asset is not set to accept automatic collection.")
    agent = dict(row)
    agent["settings"] = settings
    agent["live_mode"] = await _asset_live_mode(session, row["asset_id"])
    agent["asset_mode"] = asset_mode
    return agent


async def touch(session: AsyncSession, agent: dict, version: str) -> None:
    await session.execute(text("""
        UPDATE asset_agents
        SET last_check_in = :now, agent_version = :ver, status = 'online'
        WHERE asset_id = CAST(:id AS uuid)
    """), {"now": _now(), "ver": (version or "")[:32], "id": agent["asset_id"]})
    if agent.get("stale_alert_open"):
        await _clear_stale(session, agent)


async def _clear_stale(session: AsyncSession, agent: dict) -> None:
    from app.config import settings as app_settings
    from services.shared.internal_auth import internal_headers
    import httpx

    url = app_settings.alert_service_url.rstrip("/") + "/api/v1/alerts/collection-stale"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(url, headers=internal_headers(app_settings), json={
                "asset_id": agent["asset_id"], "client_id": agent["client_id"],
                "hostname": agent["hostname"], "open": False,
            })
        if response.status_code < 300:
            await session.execute(text(
                "UPDATE asset_agents SET stale_alert_open = false WHERE asset_id = CAST(:id AS uuid)"
            ), {"id": agent["asset_id"]})
    except Exception as exc:
        logger.warning("could not clear stale alert for %s: %s", agent["asset_id"], type(exc).__name__)


async def store_samples(session: AsyncSession, agent: dict, points: list[dict]) -> int:
    for point in points:
        await session.execute(text("""
            INSERT INTO collection_samples (id, client_id, asset_id, time, metric_name, value, unit)
            VALUES (:id, CAST(:c AS uuid), CAST(:a AS uuid), :t, :name, :value, :unit)
        """), {
            "id": uuid.uuid4(), "c": agent["client_id"], "a": agent["asset_id"],
            "t": point["time"], "name": point["name"], "value": point["value"], "unit": point.get("unit"),
        })
    await session.execute(text(
        "DELETE FROM collection_samples WHERE asset_id = CAST(:a AS uuid) AND time < now() - interval '1 day'"
    ), {"a": agent["asset_id"]})
    await _push_analytics(agent["asset_id"], points)
    return len(points)


async def _push_analytics(asset_id: str, points: list[dict]) -> None:
    from app.config import settings as app_settings
    from services.shared.internal_auth import internal_headers
    import httpx

    readings = [{
        "metric_name": point["name"][:32],
        "value": point["value"],
        "unit": point.get("unit"),
        "time": point["time"].isoformat() if isinstance(point["time"], datetime) else point["time"],
    } for point in points]
    if not readings:
        return
    url = app_settings.analytics_service_url.rstrip("/") + "/api/v1/health/internal/readings"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(url, headers=internal_headers(app_settings), json={"asset_id": asset_id, "readings": readings})
    except Exception as exc:
        logger.warning("metric push failed for %s: %s", asset_id, type(exc).__name__)


def due_for_grade(agent: dict, now: datetime | None = None) -> bool:
    now = now or _now()
    last = agent.get("last_graded_at")
    if last is None:
        return True
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    every = int(agent["settings"].get("grade_every_seconds") or DEFAULT_GRADE)
    return (now - last).total_seconds() >= every


def snapshot_document(agent: dict, points: list[dict]) -> dict:
    categories: dict = {}
    for point in points:
        name = point["name"]
        category, _, metric = name.partition(".")
        if not metric:
            category, metric = "system", name
        bucket = categories.setdefault(category, {"metrics": {}})
        bucket["metrics"][metric] = {"value": point["value"], "unit": point.get("unit") or ""}
    return {
        "schema_version": "2",
        "machine_id": agent["machine_id"],
        "collected_at": _now().isoformat(),
        "machine": {"hostname": agent["hostname"], "os": "linux", "id": agent["machine_id"]},
        "summary": {},
        "categories": categories,
        "findings": [],
    }


async def grade_bytes(session: AsyncSession, *, agent: dict, filename: str, payload: bytes) -> dict:
    """Run the same grade path an uploaded capture uses, then store the analysis."""
    from app.services.minio_client import get_minio_client
    from app.services.threshold_evaluator import apply_thresholds, get_effective_thresholds
    from services.shared.health_scoring import resolve_system_type

    upload_id = uuid.uuid4()
    created = _now()
    stamp = created.strftime("%Y%m%d_%H%M%S")
    object_name = f"collection/{stamp}/{upload_id}/{filename}"
    client = get_minio_client()
    minio_path = client.upload_file(payload, object_name=object_name, content_type="application/octet-stream")
    record = UploadRecord(
        id=upload_id,
        filename=filename,
        original_name=filename,
        file_size=len(payload),
        checksum=hashlib.md5(payload).hexdigest(),
        content_type="application/json" if filename.endswith(".json") else "application/octet-stream",
        client_id=agent["client_id"],
        asset_id=agent["asset_id"],
        metadata_json={"source": "collection", "input_kind": "auto"},
        status=UploadStatus.PROCESSING,
        minio_path=minio_path,
        created_at=created,
    )
    session.add(record)
    await session.commit()

    config, _partner = await load_config(session, agent["asset_id"])
    machine_hint, collected_at = filename_hint(filename)
    result = grade_upload(
        filename, payload, None, config,
        filename_machine_id=machine_hint, collected_at=collected_at, uploaded_at=created,
    )
    if result is None:
        document = load_diagnostic_payload(payload)
        system = document.get("machine") or document.get("system") or {}
        json_machine = str(document.get("machine_id") or system.get("id") or system.get("machine_id") or agent["machine_id"])
        when = collected_at or _now()
        result = parse_diagnostic_json(document, machine_hint or json_machine, when)
        os_version = (await session.execute(text(
            "SELECT os_version FROM assets WHERE id = CAST(:id AS uuid)"
        ), {"id": agent["asset_id"]})).scalar_one_or_none()
        try:
            policy = await get_effective_thresholds(
                session, asset_id=agent["asset_id"], tenant_id=agent["client_id"],
                system_type=resolve_system_type(result.get("os_type"), os_version, (result.get("parsed_metrics") or {}).get("os_level")),
                os_version=os_version,
            )
            result = apply_thresholds(result, policy)
        except Exception as exc:
            logger.warning("threshold pass skipped for %s: %s", agent["asset_id"], type(exc).__name__)

    analysis = OutputFileAnalysis(
        upload_id=upload_id,
        asset_id=uuid.UUID(agent["asset_id"]),
        tenant_id=uuid.UUID(agent["client_id"]),
        os_type=result.get("os_type") or "",
        parser_used=result.get("parser_used") or "",
        parsed_metrics=result.get("parsed_metrics") or {},
        overall_health_score=int(result.get("overall_health_score") or 0),
        overall_status=result.get("overall_status") or "unknown",
        health_checks=result.get("health_checks") or [],
        raw_sections=result.get("raw_sections") or {},
        input_kind=result.get("input_kind") or "collector_archive",
        status="completed",
        error_message="",
        started_at=_now(),
        completed_at=_now(),
    )
    session.add(analysis)
    stored = await session.get(UploadRecord, upload_id)
    if stored is not None:
        stored.status = UploadStatus.COMPLETED
        stored.processed_at = _now()
    await session.commit()
    await session.refresh(analysis)
    analysis_id = str(analysis.id)
    asset_uuid = analysis.asset_id
    tenant_id = str(analysis.tenant_id) if analysis.tenant_id else None
    try:
        await sync_asset_from_analysis(session, analysis)
    except Exception as exc:
        logger.warning("asset sync skipped for %s: %s", agent["asset_id"], type(exc).__name__)
    await _sync_alerts(asset_uuid, tenant_id, upload_id, analysis_id, filename, result.get("findings") or [])
    await session.execute(text(
        "UPDATE asset_agents SET last_graded_at = :now WHERE asset_id = CAST(:id AS uuid)"
    ), {"now": _now(), "id": agent["asset_id"]})
    await session.commit()
    return {"upload_id": str(upload_id), "analysis_id": analysis_id, "status": "completed"}


async def _sync_alerts(asset_id, tenant_id, upload_id, analysis_id, filename, findings) -> None:
    from app.config import settings as app_settings
    from app.services.alert_bridge import synchronise_asset_alerts

    try:
        await synchronise_asset_alerts(
            findings, str(asset_id) if asset_id else None, tenant_id,
            upload_id=str(upload_id), analysis_id=analysis_id, source_filename=filename,
            is_latest=True, other_upload_ids=[], settings=app_settings,
        )
    except Exception as exc:
        logger.warning("alert sync skipped for %s: %s", asset_id, type(exc).__name__)


def finite_points(points: list[dict]) -> list[dict]:
    cleaned = []
    for point in points:
        value = point["value"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise CollectError(422, "Each metric value must be a finite number.")
        when = point["time"]
        if isinstance(when, str):
            when = datetime.fromisoformat(when.replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        cleaned.append({"name": point["name"], "value": float(value), "unit": point.get("unit"), "time": when})
    return cleaned


def report_filename(agent: dict, original: str | None) -> str:
    if original:
        name = original.replace("/", "_").replace("\\", "_")[:200]
        if name:
            return name
    stamp = _now().strftime("%Y%m%dT%H%M%SZ")
    return f"{agent['machine_id']}-{stamp}.json"


async def script_package(session: AsyncSession, client_id: str, os_name: str) -> tuple[bytes, str]:
    rows = (await session.execute(text("""
        SELECT minio_path, name, COALESCE(system_type, '') AS system_type, client_id::text AS client_id
        FROM scripts
        WHERE is_active IS TRUE AND (client_id = CAST(:c AS uuid) OR client_id IS NULL)
        ORDER BY created_at DESC
    """), {"c": client_id})).mappings().all()
    if not rows:
        raise CollectError(404, "No script package is available. Upload one on the Scripts page.")
    wanted = os_name.lower()
    ranked = sorted(rows, key=lambda row: (
        0 if (row["client_id"] and wanted and wanted in (row["system_type"] or "").lower()) else
        1 if row["client_id"] else
        2 if wanted and wanted in (row["system_type"] or "").lower() else 3
    ))
    chosen = ranked[0]
    bucket, _, key = chosen["minio_path"].partition("/")
    from app.services.minio_client import get_minio_client
    try:
        data = get_minio_client().download_file(object_name=key, bucket_name=bucket)
    except Exception as exc:
        logger.warning("script package read failed: %s", type(exc).__name__)
        raise CollectError(404, "The script package could not be read.") from exc
    filename = chosen["name"] or "script.zip"
    if not filename.lower().endswith(".zip"):
        filename += ".zip"
    return data, filename
