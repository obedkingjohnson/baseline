"""Turn an assessment into the analysis payload the upload pipeline already stores."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from services.shared.assessment.catalog import ui_category
from services.shared.assessment.config import RULEBOOK_VERSION
from services.shared.assessment.engine import Assessment
from services.shared.assessment.grades import Grade, rollup, status_for


def alert_findings(assessment: Assessment) -> list[dict[str, Any]]:
    """Findings that should open an alert for the current grade toggles.

    Critical maps to critical, Moderate to warning, Low to informational.
    Pass and Info never alert. A grade the admin has switched off is omitted
    even though the check result is still stored.
    """
    severity = {
        Grade.CRITICAL: "critical",
        Grade.MODERATE: "warning",
        Grade.LOW: "informational",
    }
    findings = []
    allowed = set(assessment.config.alert_grades)
    for check in assessment.visible():
        for item in check.issues:
            if item.grade.value not in allowed or item.grade not in severity:
                continue
            numeric = item.value if isinstance(item.value, (int, float)) and not isinstance(item.value, bool) else None
            findings.append({
                "type": "rulebook",
                "rulebook_alert": True,
                "severity": severity[item.grade],
                "grade": item.grade.value,
                "category": ui_category(check.check_id, check.category),
                "metric": item.attribute,
                "resource": item.object,
                "value": numeric,
                "message": (
                    f"{check.check_id} {item.object}: {item.attribute} = {item.value} "
                    f"({item.grade.value}, {item.band}). {item.action}"
                ),
            })
    return findings


def fill_capture_identity(parsed: dict | None, raw_sections: dict | None = None, asset: dict | None = None) -> dict:
    """Hostname, machine ID and OS level for the results page.

    The capture is read the same way an upload is matched. The asset fills
    only hostname and machine ID when the output does not contain them.
    """
    from services.shared.assessment.identity import identify_capture, os_level_from
    from services.shared.assessment.ip_address import format_ip_addresses, ip_addresses_from

    filled = dict(parsed or {})
    collection = ""
    if isinstance(raw_sections, dict):
        collection = str(raw_sections.get("collection") or "")
    if collection.strip():
        found = identify_capture("", collection)
        if not filled.get("hostname"):
            filled["hostname"] = found.get("hostname")
        if not filled.get("machine_id"):
            filled["machine_id"] = found.get("machine_id")
        if not filled.get("os_level"):
            filled["os_level"] = os_level_from(collection)
        if not filled.get("ip_address"):
            filled["ip_address"] = format_ip_addresses(ip_addresses_from(collection))
    if asset:
        if not filled.get("hostname"):
            filled["hostname"] = asset.get("hostname") or None
        if not filled.get("machine_id"):
            filled["machine_id"] = asset.get("machine_id") or None
    return filled


def to_analysis_result(assessment: Assessment, *, input_kind: str, filename_machine_id: str = "",
                       collected_at: datetime | None = None) -> dict[str, Any]:
    """Same shape parse_diagnostic_json returns, with rulebook grades in charge of the score."""
    visible = assessment.visible()
    score = assessment.score
    host = assessment.host_grade
    status = status_for(host)
    when = collected_at or datetime.now(timezone.utc)
    categories: dict[str, dict] = {}
    health_checks = []
    for check in visible:
        key = ui_category(check.check_id, check.category)
        bucket = categories.setdefault(key, {
            "label": check.category,
            "status": "not_assessed",
            "coverage": "none",
            "rulebook_grade": Grade.NOT_COLLECTED.value,
            "metrics": {},
            "findings": [],
        })
        if check.collected:
            bucket["coverage"] = "full" if bucket["coverage"] == "none" else bucket["coverage"]
        grades = [bucket["rulebook_grade"], check.grade.value if check.collected else Grade.NOT_COLLECTED.value]
        bucket["rulebook_grade"] = rollup(grades).value
        bucket["status"] = status_for(bucket["rulebook_grade"])
        shown = [
            item for item in check.issues
            if item.grade not in (Grade.PASS, Grade.NOT_COLLECTED)
            and not (item.grade is Grade.INFO and not check.info_only)
        ]
        repeated = {item.attribute for item in shown if sum(1 for other in shown if other.attribute == item.attribute) > 1}
        for item in shown:
            # One check can report the same attribute for several objects
            # (CUR for every vmo tunable, error for every errpt entry). Keying on
            # the attribute alone kept only the last one, so the card showed a
            # bare "CUR" or a harmless errdemon entry instead of the worst.
            label = f"{item.object} {item.attribute}".strip() if item.object else item.attribute
            metric_key = f"{check.check_id}:{label}" if item.attribute in repeated else f"{check.check_id}:{item.attribute}"
            bucket["metrics"][metric_key] = {
                "label": label,
                "value": item.value,
                "unit": "",
                "severity": item.grade.value.lower(),
                "grade": item.grade.value,
                "band": item.band,
                "resource": item.object,
                "recommendation": item.action,
            }
            if item.grade in (Grade.CRITICAL, Grade.MODERATE, Grade.LOW):
                health_checks.append({
                    "check_name": check.check_id,
                    "status": status_for(item.grade),
                    "score": None,
                    "message": f"{check.check_id} {item.object}: {item.attribute} = {item.value} ({item.grade.value}). {item.interpretation}",
                    "details": {
                        "category": key,
                        "grade": item.grade.value,
                        "metric": item.attribute,
                        "resource": item.object,
                        "value": item.value,
                        "band": item.band,
                        "action": item.action,
                    },
                })
                bucket["findings"].append(health_checks[-1])
    findings = alert_findings(assessment)
    identity = assessment.identity
    parsed = {
        "date": when.isoformat(),
        "schema_version": "rulebook-4.1",
        "machine_id": identity.get("machine_id") or filename_machine_id,
        "hostname": identity.get("hostname"),
        "os_type": "AIX",
        "os_level": identity.get("os_level"),
        "ip_address": identity.get("ip_address"),
        "parse_duration_ms": None,
        "system": {"hostname": identity.get("hostname"), "os": "AIX"},
        "summary": {"overall_status": status},
        "categories": categories,
        "groups": [],
        "hostname_mismatch": bool(identity.get("machine_id") and filename_machine_id and identity.get("machine_id") != filename_machine_id),
        "hostname_mismatch_detail": None,
        "assessment": {
            "rulebook_version": RULEBOOK_VERSION,
            "score_model": "collected_equal_weight",
            "score": score,
            "host_grade": host.value,
            "input_kind": input_kind,
            "fail_grades": sorted(assessment.config.fail_grades),
            "alert_grades": sorted(assessment.config.alert_grades),
            "totals": assessment.totals(),
            "categories": [
                {"category": name, "grade": grade.value}
                for name, grade in assessment.categories().items()
            ],
            "checks": [check.to_dict() for check in assessment.checks],
            "unread": assessment.unread,
        },
    }
    if parsed["hostname_mismatch"]:
        parsed["hostname_mismatch_detail"] = (
            f"Filename indicates machine '{filename_machine_id}', but the collection reports '{identity.get('machine_id')}'."
        )
    return {
        "os_type": "AIX",
        "parser_used": "rulebook_v4.1",
        "parsed_metrics": parsed,
        "overall_health_score": 0 if score is None else int(score),
        "overall_status": status if score is not None else "not_assessed",
        "health_checks": health_checks,
        "raw_sections": {},
        "hostname_mismatch": parsed["hostname_mismatch"],
        "hostname_mismatch_detail": parsed["hostname_mismatch_detail"],
        "findings": findings,
        "input_kind": input_kind,
    }
