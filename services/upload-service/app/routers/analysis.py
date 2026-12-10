"""
Analysis endpoints for uploaded diagnostic output files.

- List files by asset
- Trigger analysis (run parser + health evaluation)
- Get parsed metrics for a file
- Re-analyze a file (Run Check)
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import or_, select, desc, text

from app.config import settings as app_settings
from app.database import get_db
from services.shared.internal_auth import make_internal_auth
from services.shared.auth_deps import make_auth_dependencies
from app.models.output_file import OutputFileAnalysis
from app.models.upload import UploadRecord
from app.services.asset_sync import sync_asset_from_analysis, _generated_at

# New universal JSON pipeline  -  replaces the old raw-text OS-detection
# parser framework (auto_detect/get_parser/ParsedOutput) entirely for
# this endpoint. The old framework is left in place elsewhere, unused
# by this path, in case anything else still references it.
from app.services.json_analysis import (
    FilenameFormatError,
    TarGzExtractionError,
    filename_hint,
    load_diagnostic_payload,
    parse_diagnostic_json,
)
from app.services.alert_bridge import synchronise_asset_alerts
from app.services.threshold_evaluator import get_effective_thresholds, apply_thresholds
from app.services.rulebook_runner import grade_upload, load_config
from services.shared.health_scoring import resolve_system_type

_get_current_user = make_auth_dependencies(app_settings)[0]
router = APIRouter(prefix="/analysis", tags=["analysis"])
# User-facing routes require a valid access token. The internal
# reevaluate-thresholds route is service-to-service only and requires the
# X-Internal-Token header (it is also blocked at the nginx edge).
_user_auth = [Depends(_get_current_user)]
_internal_auth = [Depends(make_internal_auth(app_settings))]
_write_roles = make_auth_dependencies(app_settings)[1]("PLATFORM_ADMIN", "CLIENT_ADMIN", "OPERATOR")


def _parse_upload_id(upload_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(upload_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload not found") from exc


async def _check_upload_access(db: AsyncSession, current_user, upload_uuid: uuid.UUID) -> None:
    """Restricted users may only touch uploads that belong to their client."""
    if current_user.is_unrestricted:
        return
    record = (await db.execute(select(UploadRecord).where(UploadRecord.id == upload_uuid))).scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload not found")
    if not current_user.client_id or str(record.client_id or "") != current_user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this upload.")

logger = logging.getLogger(__name__)


# ─── Schemas ──────────────────────────────────────────────────────────

class FileAnalysisItem:
    """Response item for file listing."""
    analysis_id: str
    upload_id: str
    asset_id: str
    original_name: str
    file_size: int
    os_type: str
    parser_used: str
    status: str
    overall_health_score: int
    overall_status: str
    created_at: str
    completed_at: str | None
    generated_at: str | None
    error_message: str


# ─── Endpoints ────────────────────────────────────────────────────────

@router.get("/estate-summary")
async def estate_summary(
        db: AsyncSession = Depends(get_db),
        current_user=Depends(_get_current_user),
):
    """Latest score, category evidence and one point per asset per day.

    Replaces the dashboard's two requests per asset, which exhausted the
    shared office rate limit.
    """
    from services.shared.estate_summary import build_estate_summary

    assets = (await db.execute(text(
        "SELECT id, hostname, tenant_id, machine_id, os_version, system_type::text AS system_type FROM assets"
        # Clients in their retention period are left out of dashboard figures.
        " WHERE tenant_id NOT IN (SELECT id FROM clients WHERE is_active IS FALSE)"
    ))).mappings().all()
    analyses = (await db.execute(text("""
        SELECT asset_id, upload_id, overall_health_score, overall_status, parsed_metrics, health_checks, completed_at
        FROM output_file_analyses
        WHERE status = 'completed'
    """))).mappings().all()
    return build_estate_summary([dict(row) for row in assets], [dict(row) for row in analyses])


def _scoring_snapshot(analysis) -> dict:
    """Metric grades for the asset list. The full parsed document stays on the detail route."""
    from services.shared.health_scoring import scoring_snapshot

    parsed = dict(analysis.parsed_metrics or {})
    checks = analysis.health_checks if isinstance(analysis.health_checks, list) else []
    parsed["health_checks"] = checks
    return scoring_snapshot(parsed)


@router.get("/by-asset/{asset_id}")
async def list_files_by_asset(
        asset_id: str,
        db: AsyncSession = Depends(get_db),
        current_user=Depends(_get_current_user),
):
    """
    List all analyzed output files for a given asset.
    Returns enriched data including upload metadata.

    IMPORTANT: `generated_at` is the output file's OWN embedded date
    (extracted by the parser from the file's `date` command output)  - 
    this is what determines which file is the "most recent" one for
    scoring purposes. It is NOT the same as `created_at` (when the
    analysis row was created) or `completed_at` (when analysis finished
    running). A file generated weeks ago but analyzed today still has
    an old `generated_at`.
    """
    from services.shared.tenancy import assert_asset_access

    await assert_asset_access(db, current_user, asset_id)
    asset_uuid = uuid.UUID(asset_id)

    # Get analyses for this asset, joined with upload records
    stmt = (
        select(OutputFileAnalysis, UploadRecord)
        .join(UploadRecord, OutputFileAnalysis.upload_id == UploadRecord.id)
        .where(or_(
            OutputFileAnalysis.asset_id == asset_uuid,
            UploadRecord.asset_id == str(asset_uuid),
        ))
        .order_by(desc(OutputFileAnalysis.created_at))
    )
    result = await db.execute(stmt)
    rows = result.all()

    items = []
    rebound = False
    for analysis, upload in rows:
        if analysis.asset_id is None and upload.asset_id:
            analysis.asset_id = asset_uuid
            if upload.client_id:
                try:
                    analysis.tenant_id = uuid.UUID(str(upload.client_id))
                except ValueError:
                    pass
            rebound = True
        if upload.asset_id != str(asset_uuid) and analysis.asset_id == asset_uuid:
            upload.asset_id = str(asset_uuid)
            rebound = True
        from services.shared.assessment.identity import choose_collected_at
        raw_generated = (analysis.parsed_metrics or {}).get("date") if analysis.parsed_metrics else None
        generated = choose_collected_at(raw_generated, upload.created_at)
        generated_at = generated.isoformat() if generated else None

        items.append({
            "analysis_id": str(analysis.id),
            "upload_id": str(upload.id),
            "asset_id": str(analysis.asset_id),
            "original_name": upload.original_name,
            "file_size": upload.file_size,
            "os_type": analysis.os_type,
            "parser_used": analysis.parser_used,
            "status": analysis.status,
            "overall_health_score": analysis.overall_health_score,
            "overall_status": analysis.overall_status,
            "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
            "completed_at": analysis.completed_at.isoformat() if analysis.completed_at else None,
            "generated_at": generated_at,
            "error_message": analysis.error_message,
            "input_kind": getattr(analysis, "input_kind", None) or (analysis.parsed_metrics or {}).get("assessment", {}).get("input_kind"),
            "rulebook_grade": ((analysis.parsed_metrics or {}).get("assessment") or {}).get("host_grade"),
            "scoring": _scoring_snapshot(analysis),
        })

    if rebound:
        await db.commit()
        for analysis, _upload in rows:
            if analysis.status == "completed" and analysis.asset_id == asset_uuid:
                try:
                    await sync_asset_from_analysis(db, analysis)
                except Exception:
                    logger.warning("Asset sync after manual match failed for %s", analysis.id)
                break
    return {"items": items, "total": len(items)}


@router.post("/upload/{upload_id}/analyze")
async def analyze_file(
        upload_id: str,
        db: AsyncSession = Depends(get_db),
        current_user=Depends(_write_roles),
):
    """
    Trigger analysis of an uploaded file.

    1. Fetch the upload record
    2. Download file content from MinIO
    3. Auto-detect OS type and select parser
    4. Run parser, extract metrics
    5. Store results in output_file_analyses
    """
    upload_uuid = _parse_upload_id(upload_id)
    if current_user is not None:  # None only for trusted internal re-evaluation
        await _check_upload_access(db, current_user, upload_uuid)

    # Fetch upload record
    stmt = select(UploadRecord).where(UploadRecord.id == upload_uuid)
    result = await db.execute(stmt)
    upload = result.scalar_one_or_none()
    if not upload:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload not found")

    # Check if already analyzed
    stmt2 = select(OutputFileAnalysis).where(OutputFileAnalysis.upload_id == upload_uuid)
    result2 = await db.execute(stmt2)
    existing = result2.scalar_one_or_none()

    if existing and existing.status == "processing":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Analysis already in progress")

    # Fetch file content from MinIO as raw bytes  -  the archive is
    # binary, unlike the old pipeline's decoded text.
    try:
        from app.services.minio_client import get_minio_client
        client = get_minio_client()
        bucket, _, object_name = upload.minio_path.partition("/")
        raw_bytes = client.download_file(object_name=object_name, bucket_name=bucket)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve file from storage: {exc}",
        )

    # Hard fail: the filename's machine-id must have matched a real
    # asset at upload time (upload.asset_id set). If it didn't, there's
    # nothing to analyze against  -  per product direction, this is the
    # ONLY hard-failure case; a mismatch between the filename and the
    # JSON's own machine_id is a soft flag instead (handled below).
    if not upload.asset_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "This file's machine ID does not match any known asset. "
                "Upload cannot be analyzed until it is assigned to an asset."
            ),
        )

    # Create or update analysis record
    if existing:
        analysis = existing
        analysis.status = "processing"
        analysis.error_message = ""
        analysis.started_at = datetime.now(timezone.utc)
    else:
        analysis = OutputFileAnalysis(
            upload_id=upload_uuid,
            asset_id=upload.asset_id,
            tenant_id=upload.client_id,
            status="processing",
            started_at=datetime.now(timezone.utc),
        )
        db.add(analysis)

    await db.commit()
    await db.refresh(analysis)

    # Extract + parse
    try:
        _parse_start = datetime.now(timezone.utc)
        explicit = ((upload.metadata_json or {}).get("input_kind"))
        # A customer file name is only a hint. Content identity and the upload
        # time fill whatever the name does not carry.
        filename_machine_id, collected_at = filename_hint(upload.original_name)
        config, _partner = await load_config(db, str(upload.asset_id) if upload.asset_id else None)
        result = grade_upload(
            upload.original_name, raw_bytes, explicit, config,
            filename_machine_id=filename_machine_id, collected_at=collected_at,
            uploaded_at=upload.created_at,
        )
        if result is not None:
            # A raw capture keeps its rulebook score. Its named performance
            # figures follow the asset's Thresholds tab like a JSON archive's.
            from services.shared.assessment.capture_metrics import apply_capture_policy, load_capture_policy
            configured = await load_capture_policy(
                db, str(upload.asset_id) if upload.asset_id else None,
                (result.get("parsed_metrics") or {}).get("os_level"),
            )
            apply_capture_policy(result.get("parsed_metrics"), configured)
        if result is None:
            # JSON collector archive, including one whose name does not match
            # the machine-id timestamp pattern. Command text is graded above.
            from services.shared.assessment.identity import choose_collected_at
            payload = load_diagnostic_payload(raw_bytes)
            system = payload.get("machine") or payload.get("system") or {}
            json_machine = str(
                payload.get("machine_id")
                or system.get("id")
                or system.get("machine_id")
                or system.get("hostname")
                or ""
            )
            when = choose_collected_at(
                payload.get("collected_at") or payload.get("collection_time") or system.get("collected_at"),
                collected_at,
                upload.created_at,
            ) or datetime.now(timezone.utc)
            result = parse_diagnostic_json(payload, filename_machine_id or json_machine, when)
            os_version = (await db.execute(
                text("SELECT os_version FROM assets WHERE id = :id"),
                {"id": upload.asset_id},
            )).scalar_one_or_none()
            policy = await get_effective_thresholds(
                db,
                asset_id=str(upload.asset_id),
                tenant_id=str(upload.client_id) if upload.client_id else None,
                system_type=resolve_system_type(result.get("os_type"), os_version, (result.get("parsed_metrics") or {}).get("os_level")),
                os_version=os_version,
            )
            result = apply_thresholds(result, policy)
        measured_ms = round((datetime.now(timezone.utc) - _parse_start).total_seconds() * 1000, 2)
        result["parsed_metrics"]["parse_duration_ms"] = measured_ms if measured_ms > 0 else None

        if upload.asset_id:
            analysis.asset_id = uuid.UUID(str(upload.asset_id))
        if upload.client_id:
            try:
                analysis.tenant_id = uuid.UUID(str(upload.client_id))
            except ValueError:
                pass
        analysis.os_type = result["os_type"]
        analysis.parser_used = result["parser_used"]
        if hasattr(analysis, "input_kind"):
            analysis.input_kind = result.get("input_kind") or "collector_archive"
        analysis.parsed_metrics = result["parsed_metrics"]
        analysis.overall_health_score = result["overall_health_score"]
        analysis.overall_status = result["overall_status"]
        analysis.health_checks = result["health_checks"]
        analysis.raw_sections = result["raw_sections"]
        analysis.status = "completed"
        analysis.completed_at = datetime.now(timezone.utc)

        if result["hostname_mismatch"]:
            logger.warning(
                "Hostname mismatch for analysis %s: %s",
                analysis.id, result["hostname_mismatch_detail"],
            )

        upload.status = "completed"
        await db.commit()
        await db.refresh(analysis)

        # Capture plain values NOW, before calling sync_asset_from_analysis
        # or create_alerts_from_findings  -  both perform their own commits,
        # which expire every ORM object tied to this session; touching an
        # expired attribute outside an awaited context raises
        # "greenlet_spawn has not been called".
        analysis_uuid = analysis.id
        analysis_id_str = str(analysis_uuid)
        asset_uuid = analysis.asset_id
        asset_id_str = str(asset_uuid) if asset_uuid else None
        client_id_str = str(analysis.tenant_id) if analysis.tenant_id else None
        upload_id_str = str(upload.id)
        source_filename = upload.original_name
        findings = result["findings"]
        this_generated = _generated_at(analysis)
        this_completed = analysis.completed_at or analysis.created_at
        parsed_snapshot = analysis.parsed_metrics

        # Update the asset's status/health_score/last_check if this is the
        # most-recently-generated output file for it. Defensively wrapped so
        # a sync issue can never turn this already-successful analysis into
        # an error response.
        try:
            await sync_asset_from_analysis(db, analysis)
        except Exception as sync_exc:
            logger.warning(
                "Asset sync raised unexpectedly after analysis %s completed: %s",
                analysis_id_str, sync_exc,
            )

        # Open alerts belong to the newest generated file only. Older files
        # keep their alerts with status superseded. Alerts are deleted only
        # when that uploaded file is deleted.
        alerts_created = 0
        if asset_id_str:
            try:
                from app.config import settings as app_settings
                others = (await db.execute(
                    select(OutputFileAnalysis).where(
                        OutputFileAnalysis.asset_id == asset_uuid,
                        OutputFileAnalysis.status == "completed",
                        OutputFileAnalysis.id != analysis_uuid,
                    )
                )).scalars().all()
                is_latest = True
                other_upload_ids: list[str] = []
                for other in others:
                    other_upload_ids.append(str(other.upload_id))
                    other_generated = _generated_at(other)
                    other_completed = other.completed_at or other.created_at
                    if this_generated is None and other_generated is not None:
                        is_latest = False
                    elif this_generated is not None and other_generated is not None and other_generated > this_generated:
                        is_latest = False
                    elif (
                        this_generated is not None
                        and other_generated == this_generated
                        and other_completed
                        and this_completed
                        and other_completed > this_completed
                    ):
                        is_latest = False
                alerts_created = await synchronise_asset_alerts(
                    findings, asset_id_str, client_id_str,
                    upload_id=upload_id_str,
                    analysis_id=analysis_id_str,
                    source_filename=source_filename,
                    is_latest=is_latest,
                    other_upload_ids=other_upload_ids,
                    settings=app_settings,
                )
            except Exception as alert_exc:
                logger.warning(
                    "Alert creation raised unexpectedly after analysis %s completed: %s",
                    analysis_id_str, alert_exc,
                )

        # Time-series history for baselines and anomaly detection.
        if asset_id_str:
            from app.config import settings as app_settings
            from app.services.metrics_bridge import push_metric_readings
            await push_metric_readings(asset_id_str, parsed_snapshot,
                                       this_generated or this_completed or datetime.now(timezone.utc),
                                       app_settings)

        return {
            "status": "completed",
            "analysis_id": analysis_id_str,
            "os_type": result["os_type"],
            "parser_used": result["parser_used"],
            "overall_health_score": result["overall_health_score"],
            "overall_status": result["overall_status"],
            "hostname_mismatch": result["hostname_mismatch"],
            "hostname_mismatch_detail": result["hostname_mismatch_detail"],
            "alerts_created": alerts_created,
        }

    except (FilenameFormatError, TarGzExtractionError) as exc:
        analysis.status = "failed"
        analysis.error_message = str(exc)
        analysis.completed_at = datetime.now(timezone.utc)
        upload.status = "failed"
        await db.commit()
        return {"status": "failed", "error": str(exc), "analysis_id": str(analysis.id)}

    except Exception as exc:
        analysis.status = "failed"
        analysis.error_message = str(exc)
        analysis.completed_at = datetime.now(timezone.utc)
        upload.status = "failed"
        await db.commit()
        return {"status": "failed", "error": str(exc), "analysis_id": str(analysis.id)}


@router.post("/by-asset/{asset_id}/reassess-stored", dependencies=_internal_auth)
async def reassess_stored_captures(
        asset_id: str,
        db: AsyncSession = Depends(get_db),
):
    """Re-open stored uploads, extract raw command text from archives, and regrade."""
    from app.services.rulebook_runner import regrade_stored_uploads
    return await regrade_stored_uploads(db, asset_id)


@router.post("/by-asset/{asset_id}/reevaluate-thresholds", dependencies=_internal_auth)
async def reevaluate_asset_thresholds(
        asset_id: str,
        db: AsyncSession = Depends(get_db),
):
    """Re-run every completed analysis for an asset using current thresholds.

    Used after an asset override/default changes. Alert provenance synchronisation
    removes stale alerts and recreates only conditions that still breach policy.
    """
    asset_uuid = uuid.UUID(asset_id)
    rows = (await db.execute(
        select(OutputFileAnalysis).where(OutputFileAnalysis.asset_id == asset_uuid)
    )).scalars().all()
    results = []
    for row in rows:
        row.status = "pending"
        await db.commit()
        try:
            results.append(await analyze_file(str(row.upload_id), db, None))
        except Exception as exc:
            logger.warning("Threshold re-evaluation failed for upload %s: %s", row.upload_id, exc)
            results.append({"upload_id": str(row.upload_id), "status": "failed", "error": str(exc)})
    return {"asset_id": asset_id, "analyses_reprocessed": len(rows), "results": results}


@router.get("/upload/{upload_id}/analysis")
async def get_analysis(
        upload_id: str,
        db: AsyncSession = Depends(get_db),
        current_user=Depends(_get_current_user),
):
    """Get the full parsed metrics for an upload's analysis."""
    upload_uuid = _parse_upload_id(upload_id)
    await _check_upload_access(db, current_user, upload_uuid)

    stmt = select(OutputFileAnalysis).where(OutputFileAnalysis.upload_id == upload_uuid)
    result = await db.execute(stmt)
    analysis = result.scalar_one_or_none()
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found")

    asset = None
    if analysis.asset_id:
        asset = (await db.execute(text(
            "SELECT hostname, machine_id FROM assets WHERE id = :id"
        ), {"id": str(analysis.asset_id)})).mappings().first()
    from services.shared.assessment.present import fill_capture_identity
    parsed = fill_capture_identity(analysis.parsed_metrics, analysis.raw_sections, dict(asset) if asset else None)
    return {
        "analysis_id": str(analysis.id),
        "upload_id": str(analysis.upload_id),
        "asset_id": str(analysis.asset_id),
        "os_type": analysis.os_type,
        "parser_used": analysis.parser_used,
        "status": analysis.status,
        "overall_health_score": analysis.overall_health_score,
        "overall_status": analysis.overall_status,
        "health_checks": analysis.health_checks,
        "parsed_metrics": parsed,
        "raw_sections": analysis.raw_sections,
        "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
        "completed_at": analysis.completed_at.isoformat() if analysis.completed_at else None,
        "error_message": analysis.error_message,
    }


@router.post("/upload/{upload_id}/reanalyze")
async def reanalyze_file(
        upload_id: str,
        db: AsyncSession = Depends(get_db),
        current_user=Depends(_write_roles),
):
    """Re-run analysis on a previously uploaded file. Same as analyze but always re-runs."""
    upload_uuid = _parse_upload_id(upload_id)
    await _check_upload_access(db, current_user, upload_uuid)

    # Mark existing as pending so analyze will re-run
    stmt = select(OutputFileAnalysis).where(OutputFileAnalysis.upload_id == upload_uuid)
    result = await db.execute(stmt)
    existing = result.scalar_one_or_none()
    if existing:
        existing.status = "pending"
        await db.commit()

    # Delegate to analyze endpoint logic
    return await analyze_file(upload_id, db, current_user)