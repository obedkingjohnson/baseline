"""Re-score a historical JSON collector upload on the collected-only percentage.

Critical and warning findings fail. Low and healthy findings pass. Info and
unassessed findings are left out. When nothing collected remains, the old
score is kept. The original score is stored once and is never removed.
"""
from __future__ import annotations

import json
from typing import Any

from services.shared.health_scoring import canonical_severity


def _bucket(raw: object) -> str | None:
    text = str(raw or "").strip().lower().replace("-", " ").replace("_", " ")
    text = " ".join(text.split())
    if text in {"low"}:
        return "pass"
    if text in {"moderate"}:
        return "fail"
    kind = canonical_severity(text)
    if kind in {"critical", "warning"}:
        return "fail"
    if kind == "healthy":
        return "pass"
    return None


def _evidence(parsed: dict, health_checks: list | None) -> list[tuple[str, str | None]]:
    """(bucket, raw severity) for every collected item."""
    rows: list[tuple[str, str | None]] = []
    sources: list[object] = list(health_checks or [])
    if not sources:
        sources = list((parsed or {}).get("findings") or [])
    if not sources:
        categories = (parsed or {}).get("categories") or {}
        if isinstance(categories, dict):
            for category in categories.values():
                if not isinstance(category, dict):
                    continue
                metrics = category.get("metrics") or {}
                if isinstance(metrics, dict):
                    sources.extend(metric if isinstance(metric, dict) else {"severity": metric} for metric in metrics.values())
                elif category.get("status"):
                    sources.append({"severity": category.get("status")})
    for item in sources:
        raw = item.get("status") if isinstance(item, dict) else item
        if isinstance(item, dict) and not raw:
            raw = item.get("severity")
        bucket = _bucket(raw)
        if bucket:
            rows.append((bucket, str(raw or "")))
    return rows


def plan_json_rescore(score: int | None, parsed: dict | None, health_checks: list | None) -> dict[str, Any] | None:
    """Return the fields to write, or None when the row cannot be regraded.

    Idempotent: a second call keeps the original collector score and produces
    the same percentage from the same findings.
    """
    parsed = dict(parsed or {})
    evidence = _evidence(parsed, health_checks)
    if not evidence:
        return None
    passing = sum(1 for bucket, _raw in evidence if bucket == "pass")
    percent = round(100 * passing / len(evidence))
    raws = [raw for _bucket, raw in evidence]
    if any(canonical_severity(raw) == "critical" for raw in raws):
        status = "critical"
    elif any(bucket == "fail" for bucket, _raw in evidence):
        status = "warning"
    else:
        status = "healthy"
    if "collector_score" not in parsed:
        parsed["collector_score"] = score
    assessment = dict(parsed.get("assessment") or {})
    assessment.update({
        "score_model": "collected_equal_weight",
        "rescored_from": "collector_archive",
        "score": percent,
        "collected": len(evidence),
        "passing": passing,
    })
    parsed["assessment"] = assessment
    return {"overall_health_score": percent, "overall_status": status, "parsed_metrics": parsed}


def _loads(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return value


def rescore_archived_row(row: dict) -> dict[str, Any] | None:
    """Plan one output_file_analyses row. Raw command captures are left alone."""
    kind = str(row.get("input_kind") or "collector_archive")
    if kind == "raw_command_output":
        return None
    raw_sections = _loads(row.get("raw_sections")) or {}
    collection = raw_sections.get("collection") if isinstance(raw_sections, dict) else None
    from services.shared.assessment.detect import has_command_capture
    if isinstance(collection, str) and has_command_capture(collection):
        return None
    parsed = _loads(row.get("parsed_metrics")) or {}
    checks = _loads(row.get("health_checks")) or []
    if not isinstance(parsed, dict) or not isinstance(checks, list):
        return None
    return plan_json_rescore(row.get("overall_health_score"), parsed, checks)


async def apply_historical_rescore(execute) -> dict[str, int]:
    """Update collector rows in place. Raw captures and ungradable rows are kept.

    ``execute`` is an AsyncSession or connection ``execute``. Nothing is deleted.
    """
    from sqlalchemy import text
    table = await execute(text("SELECT to_regclass('public.output_file_analyses')"))
    if not table.scalar():
        return {"rescored": 0, "kept": 0}
    rows = (await execute(text(
        """SELECT id::text AS id, overall_health_score, parsed_metrics, health_checks,
                  input_kind, raw_sections
           FROM output_file_analyses
           WHERE status = 'completed'"""
    ))).mappings().all()
    rescored = 0
    kept = 0
    for row in rows:
        planned = rescore_archived_row(dict(row))
        if not planned:
            kept += 1
            continue
        await execute(text(
            """UPDATE output_file_analyses
               SET overall_health_score = :score, overall_status = :status,
                   parsed_metrics = CAST(:parsed AS JSONB)
               WHERE id = :id"""
        ), {
            "id": row["id"],
            "score": planned["overall_health_score"],
            "status": planned["overall_status"],
            "parsed": json.dumps(planned["parsed_metrics"]),
        })
        rescored += 1
    return {"rescored": rescored, "kept": kept}


async def apply_raw_capture_rescore(execute) -> dict[str, int]:
    """Regrade stored raw captures with the rulebook. Safe to run more than once.

    JSON-only archives are left for apply_historical_rescore. Rows that are
    not Appendix A or aix-snapit captures are kept. Nothing is deleted.
    """
    from sqlalchemy import text
    from services.shared.assessment import assess, to_analysis_result
    from services.shared.assessment.config import config_from_payload
    from services.shared.assessment.detect import has_command_capture

    table = await execute(text("SELECT to_regclass('public.output_file_analyses')"))
    if not table.scalar():
        return {"rescored": 0, "kept": 0}
    rows = (await execute(text(
        """SELECT id::text AS id, raw_sections->>'collection' AS collection,
                  COALESCE(input_kind, 'collector_archive') AS input_kind
           FROM output_file_analyses
           WHERE status = 'completed' AND raw_sections ? 'collection'"""
    ))).mappings().all()
    config = config_from_payload({})
    rescored = 0
    kept = 0
    for row in rows:
        collection = row["collection"] or ""
        if not has_command_capture(collection):
            kept += 1
            continue
        kind = row["input_kind"] or "raw_command_output"
        result = to_analysis_result(assess(collection, config), input_kind=kind)
        await execute(text(
            """UPDATE output_file_analyses
               SET overall_health_score = :score, overall_status = :status,
                   parsed_metrics = CAST(:parsed AS JSONB),
                   health_checks = CAST(:checks AS JSONB)
               WHERE id = :id"""
        ), {
            "id": row["id"],
            "score": result["overall_health_score"],
            "status": result["overall_status"],
            "parsed": json.dumps(result["parsed_metrics"]),
            "checks": json.dumps(result["health_checks"]),
        })
        rescored += 1
    return {"rescored": rescored, "kept": kept}
