"""Platform settings for the v4.1 rulebook: enabled checks, thresholds, alerts, site inputs, VIOS dates."""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from services.shared.assessment.catalog import CHECKS
from services.shared.assessment.config import (
    DEFAULT_SITE,
    DEFAULT_VIOS_SUPPORT,
    RULEBOOK_VERSION,
    config_from_payload,
    default_settings_payload,
)
from services.shared.assessment.engine import assess
from services.shared.assessment.json_rescore import apply_historical_rescore
from services.shared.assessment.capture_metrics import apply_capture_policy, load_capture_policy
from services.shared.assessment.present import to_analysis_result
from services.shared.assessment.stored_capture import should_regrade_collection
from services.shared.auth_deps import make_auth_dependencies
from services.shared.platform_settings import load, save
from app.config import settings as app_settings

router = APIRouter(prefix="/settings/assessment", tags=["assessment"])
_current, _require, _, _ = make_auth_dependencies(app_settings)
_admin = _require("PLATFORM_ADMIN")
_KEY = "assessment_rulebook"
_GRADES = {"Critical", "Moderate", "Low", "Pass", "Info"}


def _public_checks(stored: dict) -> list[dict]:
    enabled = stored.get("enabled") or {}
    thresholds = stored.get("thresholds") or {}
    rows = []
    for spec in CHECKS:
        rows.append({
            "id": spec["id"],
            "title": spec["title"],
            "category": spec["category"],
            "info_only": spec["info_only"],
            "enabled": bool(enabled.get(spec["id"], True)),
            "thresholds": [
                {
                    **item,
                    "moderate": (thresholds.get(spec["id"]) or {}).get(item["key"], {}).get("moderate", item["moderate"]),
                    "critical": (thresholds.get(spec["id"]) or {}).get(item["key"], {}).get("critical", item["critical"]),
                    "moderate_default": item["moderate"],
                    "critical_default": item["critical"],
                }
                for item in spec["thresholds"]
            ],
        })
    return rows


async def _support(session: AsyncSession) -> list[dict]:
    try:
        rows = (await session.execute(text(
            "SELECT stream, end_of_fix_support::text AS end_of_fix_support, estimated "
            "FROM vios_support_dates ORDER BY stream"
        ))).mappings().all()
    except Exception:
        await session.rollback()
        rows = []
    if not rows:
        return list(DEFAULT_VIOS_SUPPORT)
    return [
        {"stream": row["stream"], "end_of_fix_support": str(row["end_of_fix_support"])[:10], "estimated": bool(row["estimated"])}
        for row in rows
    ]


@router.get("")
async def get_assessment_settings(session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    stored = await load(session, _KEY, default_settings_payload(), fresh=True)
    return {
        "rulebook_version": RULEBOOK_VERSION,
        "fail_grades": list(stored.get("fail_grades") or ["Critical", "Moderate"]),
        "alert_grades": list(stored.get("alert_grades") or ["Critical", "Moderate"]),
        "site": {**DEFAULT_SITE, **(stored.get("site") or {})},
        "site_defaults": DEFAULT_SITE,
        "checks": _public_checks(stored),
        "vios_support": await _support(session),
        "scoring": {
            "model": "collected_equal_weight",
            "summary": "Only collected checks count, each equally. Critical and Moderate fail by default. Low and Pass do not. Info and not-collected checks are excluded. A disabled check is hidden and left out of the score; turning it back on restores that score.",
        },
    }


def _support_date(value: Any) -> date:
    text_value = str(value or "")[:10]
    for pattern in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text_value, pattern).date()
        except ValueError:
            continue
    raise HTTPException(status_code=422, detail=f"Unrecognised support date '{value}'.")


def _clean_grades(values: list, field: str) -> list[str]:
    cleaned = []
    for value in values or []:
        if value not in _GRADES:
            raise HTTPException(status_code=422, detail=f"{field} has an unknown grade '{value}'.")
        if value not in cleaned:
            cleaned.append(value)
    return cleaned


@router.put("")
async def save_assessment_settings(body: dict[str, Any], session: AsyncSession = Depends(get_db), user=Depends(_admin)):
    current = await load(session, _KEY, default_settings_payload(), fresh=True)
    payload = {
        "rulebook_version": RULEBOOK_VERSION,
        "fail_grades": _clean_grades(body.get("fail_grades", current.get("fail_grades")), "fail_grades"),
        "alert_grades": _clean_grades(body.get("alert_grades", current.get("alert_grades")), "alert_grades"),
        "enabled": dict(current.get("enabled") or {}),
        "thresholds": dict(current.get("thresholds") or {}),
        "site": {**DEFAULT_SITE, **(current.get("site") or {})},
    }
    if "enabled" in body and isinstance(body["enabled"], dict):
        payload["enabled"].update({str(k): bool(v) for k, v in body["enabled"].items() if str(k)})
    if "thresholds" in body and isinstance(body["thresholds"], dict):
        for check_id, keys in body["thresholds"].items():
            if keys is None:
                payload["thresholds"].pop(str(check_id), None)
                continue
            target = dict(payload["thresholds"].get(str(check_id)) or {})
            for key, bounds in (keys or {}).items():
                if bounds is None:
                    target.pop(str(key), None)
                    continue
                stored = dict(target.get(str(key)) or {})
                for edge in ("moderate", "critical"):
                    if edge in bounds:
                        stored[edge] = None if bounds[edge] is None else float(bounds[edge])
                target[str(key)] = stored
            payload["thresholds"][str(check_id)] = target
    if isinstance(body.get("site"), dict):
        payload["site"].update(body["site"])
    await save(session, _KEY, payload, updated_by=getattr(user, "id", None))
    if isinstance(body.get("vios_support"), list):
        try:
            await session.execute(text("DELETE FROM vios_support_dates"))
            for row in body["vios_support"]:
                await session.execute(text(
                    "INSERT INTO vios_support_dates (stream, end_of_fix_support, estimated) "
                    "VALUES (:stream, :ends, :estimated)"
                ), {
                    "stream": row["stream"],
                    "ends": _support_date(row.get("end_of_fix_support")),
                    "estimated": bool(row.get("estimated")),
                })
            await session.commit()
        except HTTPException:
            await session.rollback()
            raise
        except Exception as exc:
            await session.rollback()
            missing = "does not exist" in str(exc)
            raise HTTPException(
                status_code=503 if missing else 422,
                detail="VIOS support dates are not available until the database migration has run." if missing else "Could not save the VIOS support dates.",
            ) from exc
    rescored = await _rescore(session, payload, await _support(session))
    return {"saved": True, "rescored": rescored}


@router.post("/rescore-json")
async def rescore_historical_json(session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    """Regrade collector JSON uploads. Rows that cannot be graded keep their score."""
    try:
        result = await apply_historical_rescore(session.execute)
    except Exception as exc:
        await session.rollback()
        missing = "does not exist" in str(exc)
        raise HTTPException(status_code=503 if missing else 422, detail="Historical JSON uploads could not be rescored.") from exc
    await session.commit()
    return result


async def _rescore(session: AsyncSession, payload: dict, support: list[dict]) -> int:
    """Regrade stored raw captures so a toggle or threshold edit shows up immediately."""
    from services.shared.assessment.config import config_from_payload
    try:
        rows = (await session.execute(text(
            """SELECT id::text AS id, raw_sections->>'collection' AS collection, asset_id::text AS asset_id,
                      COALESCE(parsed_metrics->'assessment'->>'input_kind', input_kind, 'raw_command_output') AS input_kind
               FROM output_file_analyses
               WHERE status = 'completed' AND raw_sections ? 'collection'"""
        ))).mappings().all()
    except Exception:
        await session.rollback()
        return 0
    count = 0
    for row in rows:
        if not row["collection"]:
            continue
        config = config_from_payload(payload, vios_support=support)
        result = to_analysis_result(assess(row["collection"], config), input_kind=row["input_kind"] or "raw_command_output")
        result["raw_sections"] = {"collection": row["collection"]}
        apply_capture_policy(result["parsed_metrics"], await load_capture_policy(session, row["asset_id"]))
        await session.execute(text(
            """UPDATE output_file_analyses
               SET overall_health_score = :score, overall_status = :status,
                   parsed_metrics = CAST(:parsed AS JSONB), health_checks = CAST(:checks AS JSONB),
                   input_kind = :kind
               WHERE id = :id"""
        ), {
            "id": row["id"],
            "score": result["overall_health_score"],
            "status": result["overall_status"],
            "parsed": json.dumps(result["parsed_metrics"]),
            "checks": json.dumps(result["health_checks"]),
            "kind": result["input_kind"],
        })
        count += 1
    if count:
        await session.commit()
    return count


async def rescore_asset_captures(session: AsyncSession, asset_id: str) -> int:
    """Regrade this asset's stored raw captures with its site inputs and VIOS partner."""
    stored = await load(session, _KEY, default_settings_payload(), fresh=True)
    support = await _support(session)
    asset = (await session.execute(text(
        "SELECT assessment_inputs, vios_partner_id::text AS partner FROM assets WHERE id = :id"
    ), {"id": asset_id})).mappings().first()
    partner = ""
    inputs = None
    if asset:
        inputs = asset["assessment_inputs"] if isinstance(asset["assessment_inputs"], dict) else None
        if asset["partner"]:
            try:
                partner_row = (await session.execute(text(
                    """SELECT raw_sections->>'collection' AS collection
                       FROM output_file_analyses
                       WHERE asset_id = :id AND status = 'completed'
                       ORDER BY completed_at DESC NULLS LAST LIMIT 1"""
                ), {"id": asset["partner"]})).first()
                partner = (partner_row[0] or "") if partner_row else ""
            except Exception:
                await session.rollback()
                partner = ""
    config = config_from_payload(stored, vios_support=support, asset_inputs=inputs, partner_text=partner)
    configured = await load_capture_policy(session, asset_id)
    try:
        rows = (await session.execute(text(
            """SELECT id::text AS id, raw_sections->>'collection' AS collection,
                      parsed_metrics,
                      COALESCE(input_kind, 'collector_archive') AS input_kind
               FROM output_file_analyses
               WHERE asset_id = :id AND status = 'completed' AND raw_sections ? 'collection'"""
        ), {"id": asset_id})).mappings().all()
    except Exception:
        await session.rollback()
        return 0
    count = 0
    for row in rows:
        collection = row["collection"] or ""
        kind = row["input_kind"] or "collector_archive"
        parsed = row["parsed_metrics"] if isinstance(row["parsed_metrics"], dict) else {}
        if isinstance(row["parsed_metrics"], str):
            try:
                parsed = json.loads(row["parsed_metrics"])
            except json.JSONDecodeError:
                parsed = {}
        if not should_regrade_collection(collection, parsed, kind):
            continue
        result = to_analysis_result(assess(collection, config), input_kind=kind)
        result["raw_sections"] = {"collection": collection}
        apply_capture_policy(result["parsed_metrics"], configured)
        await session.execute(text(
            """UPDATE output_file_analyses
               SET overall_health_score = :score, overall_status = :status,
                   parsed_metrics = CAST(:parsed AS JSONB), health_checks = CAST(:checks AS JSONB),
                   input_kind = :kind
               WHERE id = :id"""
        ), {
            "id": row["id"],
            "score": result["overall_health_score"],
            "status": result["overall_status"],
            "parsed": json.dumps(result["parsed_metrics"]),
            "checks": json.dumps(result["health_checks"]),
            "kind": result["input_kind"],
        })
        count += 1
    if count:
        await session.commit()
    return count


async def persist_exclusion_scores(session: AsyncSession, asset_id: str) -> int:
    """Recompute the asset headline from stored checks. Never rewrite the file.

    An uploaded file keeps the score from its own analysis. Unticking
    "Include in score" changes only ``assets.health_score`` and the asset
    status the inventory card reads.
    """
    from services.shared.health_scoring import asset_score

    asset = (await session.execute(text(
        "SELECT assessment_inputs FROM assets WHERE id = CAST(:id AS uuid)"
    ), {"id": asset_id})).mappings().first()
    inputs = asset["assessment_inputs"] if asset and isinstance(asset["assessment_inputs"], dict) else {}
    categories = inputs.get("excluded_categories") or []
    checks = inputs.get("excluded_checks") or []
    rows = (await session.execute(text(
        """SELECT id::text AS id, parsed_metrics, health_checks, overall_health_score, overall_status,
                  COALESCE(parsed_metrics->>'date', '') AS generated
           FROM output_file_analyses
           WHERE asset_id = CAST(:id AS uuid) AND status = 'completed'"""
    ), {"id": asset_id})).mappings().all()
    updated = 0
    latest_stamp = ""
    latest_score = None
    latest_status = "not_assessed"
    saw = False
    for row in rows:
        parsed = dict(row["parsed_metrics"]) if isinstance(row["parsed_metrics"], dict) else {}
        health_checks = row["health_checks"] if isinstance(row["health_checks"], list) else []
        parsed["health_checks"] = health_checks
        score, status = asset_score(parsed, categories, checks, row["overall_health_score"], row["overall_status"])
        saw = True
        stamp = row["generated"] or ""
        if stamp >= latest_stamp:
            latest_stamp = stamp
            latest_score = score
            latest_status = str(status or "not_assessed")
    if saw:
        await _write_asset_headline(session, asset_id, None if latest_score is None else float(latest_score), latest_status)
        updated += 1
        await session.commit()
    return updated


_ASSET_STATUS = {
    "healthy": "ONLINE",
    "pass": "ONLINE",
    "passed": "ONLINE",
    "low": "ONLINE",
    "online": "ONLINE",
    "warning": "WARNING",
    "moderate": "WARNING",
    "critical": "CRITICAL",
    "not_assessed": "UNKNOWN",
    "unknown": "UNKNOWN",
}


async def _write_asset_headline(session: AsyncSession, asset_id: str, score: float | None, status: str) -> None:
    """Store the asset headline. The file's analysis row is left untouched."""
    params = {
        "id": asset_id,
        "score": score,
        "status": _ASSET_STATUS.get(str(status or "").strip().lower(), "UNKNOWN"),
    }
    try:
        async with session.begin_nested():
            await session.execute(text(
                """UPDATE assets
                   SET status = CAST(:status AS assetstatus),
                       health_score = :score,
                       last_check = NOW()
                   WHERE id = CAST(:id AS uuid)"""
            ), params)
    except Exception:
        await session.execute(text(
            """UPDATE assets
               SET health_score = :score, last_check = NOW()
               WHERE id = CAST(:id AS uuid)"""
        ), params)


async def refresh_asset_scores(session: AsyncSession, asset_id: str) -> dict:
    """Regrade raw captures, then recalculate JSON archives from stored metrics.

    A JSON-only asset has nothing to regrade. That is a successful
    recalculation, not the raw-capture reassess error.
    """
    raw = 0
    try:
        raw = await rescore_asset_captures(session, asset_id)
    except Exception:
        await session.rollback()
    updated = await persist_exclusion_scores(session, asset_id)
    return {"rescored_raw": raw, "updated": updated}
