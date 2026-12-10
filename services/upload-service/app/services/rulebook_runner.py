"""Load rulebook settings and grade a raw capture or an archive that contains one."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from services.shared.assessment import (
    KIND_ARCHIVE,
    KIND_RAW,
    assess,
    config_from_payload,
    detect_input,
    to_analysis_result,
)
from services.shared.assessment.config import DEFAULT_VIOS_SUPPORT, default_settings_payload
from services.shared.assessment.identity import choose_collected_at
from services.shared.assessment.detect import recover_collection
from services.shared.platform_settings import load

SETTINGS_KEY = "assessment_rulebook"


async def load_config(session: AsyncSession, asset_id: str | None) -> tuple[object, str]:
    """Return (AssessmentConfig, partner collection text). Missing tables fall back to defaults."""
    stored = await load(session, SETTINGS_KEY, default_settings_payload())
    support = list(DEFAULT_VIOS_SUPPORT)
    try:
        async with session.begin_nested():
            rows = (await session.execute(text(
                "SELECT stream, end_of_fix_support::text AS end_of_fix_support, estimated FROM vios_support_dates"
            ))).mappings().all()
        if rows:
            support = [
                {"stream": row["stream"], "end_of_fix_support": str(row["end_of_fix_support"])[:10], "estimated": bool(row["estimated"])}
                for row in rows
            ]
    except Exception:
        pass
    asset_inputs = None
    partner = ""
    if asset_id:
        asset = None
        try:
            async with session.begin_nested():
                asset = (await session.execute(text(
                    "SELECT assessment_inputs, vios_partner_id::text AS partner FROM assets WHERE id = :id"
                ), {"id": asset_id})).mappings().first()
        except Exception:
            asset = None
        if asset:
            asset_inputs = asset["assessment_inputs"] if isinstance(asset["assessment_inputs"], dict) else None
            try:
                async with session.begin_nested():
                    link = (await session.execute(text(
                        """SELECT a.rulebook_id::text AS asset_rb, c.default_rulebook_id::text AS client_rb
                           FROM assets a LEFT JOIN clients c ON c.id = a.tenant_id
                           WHERE a.id = :id"""
                    ), {"id": asset_id})).mappings().first()
                chosen = (link["asset_rb"] or link["client_rb"]) if link else None
                if chosen:
                    async with session.begin_nested():
                        definition = (await session.execute(text(
                            "SELECT definition FROM rulebooks WHERE id = :id"
                        ), {"id": chosen})).scalar_one_or_none()
                    if isinstance(definition, str):
                        import json as _json
                        definition = _json.loads(definition)
                    if isinstance(definition, dict):
                        stored = {**stored, **{k: v for k, v in definition.items() if k in stored}}
            except Exception:
                pass
            if asset["partner"]:
                try:
                    async with session.begin_nested():
                        partner_row = (await session.execute(text(
                            """SELECT raw_sections->>'collection' AS collection
                               FROM output_file_analyses
                               WHERE asset_id = :id AND status = 'completed'
                               ORDER BY completed_at DESC NULLS LAST LIMIT 1"""
                        ), {"id": asset["partner"]})).first()
                    partner = (partner_row[0] or "") if partner_row else ""
                except Exception:
                    partner = ""
    return config_from_payload(stored, vios_support=support, asset_inputs=asset_inputs, partner_text=partner), partner


def grade_upload(filename: str, payload: bytes, explicit: str | None, config, *,
                 filename_machine_id: str = "", collected_at: datetime | None = None,
                 uploaded_at: datetime | None = None) -> dict | None:
    """Return a rulebook analysis result, or None when this is a JSON-only archive.

    A collector archive that also carries ##### markers is graded by the rulebook
    and keeps the collector_archive label. A manual capture is labelled
    raw_command_output.
    """
    kind = detect_input(filename, payload, explicit)
    if kind == KIND_ARCHIVE:
        # Gzip of the command text, or a tar member that holds it, is still
        # a raw capture. A JSON-only archive has no ##### markers.
        text = recover_collection(payload)
        if not text.strip():
            return None
        if payload[:2] == b"\x1f\x8b":
            from services.shared.assessment.stored_capture import opens_as_tar
            if not opens_as_tar(payload):
                kind = KIND_RAW
    else:
        text = payload.decode("utf-8", errors="replace")
        kind = KIND_RAW
    graded = assess(text, config)
    # The date command in the capture wins. A filename stamp is only a fallback,
    # and an unreadable or implausible time falls back to when the file was uploaded.
    when = choose_collected_at(
        (graded.identity or {}).get("collected_at"),
        collected_at,
        uploaded_at,
    )
    result = to_analysis_result(
        graded,
        input_kind=kind,
        filename_machine_id=filename_machine_id,
        collected_at=when or datetime.now(timezone.utc),
    )
    result["raw_sections"] = {"collection": text}
    from services.shared.assessment.detect import has_command_capture
    if text.strip() and not has_command_capture(text):
        note = (
            "No ##### command markers were found. Checks that need those sections are not collected. "
            "The file name is not required to match a pattern. Identity uses the capture text when it "
            "contains a hostname or machine id, and the upload time when the capture has no clock."
        )
        result["parsed_metrics"]["capture_note"] = note
    return result


def _download_upload(bucket: str, key: str) -> bytes:
    from app.services.minio_client import get_minio_client
    return get_minio_client().download_file(object_name=key, bucket_name=bucket)


async def regrade_stored_uploads(session: AsyncSession, asset_id: str | None = None, *,
                                 pending_only: bool = False) -> dict:
    """Re-read stored upload files and grade the ones that are raw captures.

    Rows whose saved analysis has no ``collection`` text are the historical
    threshold results. The command text is still the object named by
    ``upload_records.minio_path``. JSON-only archives are left unchanged.

    Each row is committed before the next file is opened. The download and
    the grade run with no transaction open, so a slow object store cannot
    trip ``idle_in_transaction_session_timeout`` or sit behind the migration's
    ACCESS EXCLUSIVE lock. ``pending_only`` skips rows already graded from a
    stored capture or already marked JSON-only, which is how a migrate resumes.
    """
    import json
    from services.shared.assessment.stored_capture import plan_file_rescore, read_stored_upload

    sql = """
        SELECT a.id::text AS id
        FROM output_file_analyses a
        JOIN upload_records u ON u.id = a.upload_id
        WHERE a.status = 'completed'
    """
    params: dict = {}
    if pending_only:
        sql += """
          AND position('##### [' in coalesce(a.raw_sections->>'collection', '')) = 0
          AND coalesce(a.parsed_metrics->>'archive_contents', '') <> 'json_only'
        """
    if asset_id:
        sql += " AND (a.asset_id::text = :asset_id OR u.asset_id = :asset_id)"
        params["asset_id"] = asset_id
    sql += " ORDER BY a.id"
    ids = [row[0] for row in (await session.execute(text(sql), params)).all()]
    # Release the read transaction before any file is opened.
    await session.commit()
    rescored = 0
    kept = 0
    for analysis_id in ids:
        async with session.begin():
            row = (await session.execute(text(
                """SELECT a.id::text AS id, a.raw_sections, a.parsed_metrics,
                          a.asset_id::text AS asset_id, u.original_name, u.minio_path, u.metadata_json
                   FROM output_file_analyses a
                   JOIN upload_records u ON u.id = a.upload_id
                   WHERE a.id = :id AND a.status = 'completed'"""
            ), {"id": analysis_id})).mappings().first()
            snapshot = dict(row) if row is not None else None
            config = None
            configured: dict = {}
            if snapshot is not None:
                config, _partner = await load_config(session, snapshot["asset_id"])
                from services.shared.assessment.capture_metrics import load_capture_policy
                configured = await load_capture_policy(session, snapshot["asset_id"])
        if snapshot is None or config is None:
            continue
        # No transaction is open across the object-store read or the grade.
        payload = read_stored_upload(snapshot["minio_path"], _download_upload)
        sections = snapshot["raw_sections"] if isinstance(snapshot["raw_sections"], dict) else {}
        explicit = None
        meta = snapshot["metadata_json"] if isinstance(snapshot["metadata_json"], dict) else {}
        if meta:
            explicit = meta.get("input_kind")
        planned = plan_file_rescore(payload, sections, snapshot["original_name"] or "", explicit, config)
        if planned is not None:
            from services.shared.assessment.capture_metrics import apply_capture_policy
            apply_capture_policy(planned.get("parsed_metrics"), configured)
        async with session.begin():
            if planned is None:
                parsed = snapshot["parsed_metrics"] if isinstance(snapshot["parsed_metrics"], dict) else {}
                if payload and parsed.get("archive_contents") != "json_only":
                    parsed = {**parsed, "archive_contents": "json_only"}
                    await session.execute(text(
                        "UPDATE output_file_analyses SET parsed_metrics = CAST(:parsed AS JSONB) WHERE id = :id"
                    ), {"id": snapshot["id"], "parsed": json.dumps(parsed)})
                kept += 1
            else:
                await session.execute(text(
                    """UPDATE output_file_analyses
                       SET overall_health_score = :score, overall_status = :status,
                           parsed_metrics = CAST(:parsed AS JSONB),
                           health_checks = CAST(:checks AS JSONB),
                           raw_sections = CAST(:raw AS JSONB),
                           input_kind = :kind
                       WHERE id = :id"""
                ), {
                    "id": snapshot["id"],
                    "score": planned["overall_health_score"],
                    "status": planned["overall_status"],
                    "parsed": json.dumps(planned["parsed_metrics"]),
                    "checks": json.dumps(planned["health_checks"]),
                    "raw": json.dumps(planned["raw_sections"]),
                    "kind": planned["input_kind"],
                })
                rescored += 1
    latest = None
    if asset_id:
        latest = (await session.execute(text(
            """SELECT overall_health_score, overall_status,
                      parsed_metrics->'assessment'->>'host_grade' AS grade
               FROM output_file_analyses
               WHERE asset_id::text = :id AND status = 'completed'
               ORDER BY completed_at DESC NULLS LAST LIMIT 1"""
        ), {"id": asset_id})).mappings().first()
    return {
        "rescored": rescored,
        "kept": kept,
        "score": None if latest is None else latest["overall_health_score"],
        "status": None if latest is None else latest["overall_status"],
        "grade": None if latest is None else latest["grade"],
    }
