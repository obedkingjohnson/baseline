"""Turn an assessment into the analysis payload the upload pipeline already stores."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from services.shared.assessment.capture_metrics import CAPTURE_METRICS_VERSION
from services.shared.assessment.catalog import ui_category
from services.shared.assessment.config import RULEBOOK_VERSION
from services.shared.assessment.engine import Assessment
from services.shared.assessment.grades import Grade, rollup, status_for


# Capture metrics that already show the same figure under its catalogue name.
_COVERED_BY_CAPTURE = frozenset({("MEM-05", "used %")})

_GRADE_RANK = {"Pass": 1, "Info": 1, "Low": 2, "Moderate": 3, "Critical": 4}

# Rulebook bands that sit behind one issue attribute: (check, attribute) -> threshold key.
_RULE_THRESHOLDS = {
    ("OS-06", "dump fit %"): "dump_fit",
    ("OS-08", "TEMP repeats"): "temp_repeats",
    ("OS-10", "%Used"): "pct_used",
    ("OS-10", "%Iused"): "pct_iused",
    ("CPU-02", "VP:EC"): "vp_ec",
    ("CPU-06", "AVG busy"): "busy",
    ("CPU-06", "AVG %entc"): "entc",
    ("CPU-06", "MIN app"): "app",
    ("CPU-07", "AVG us+sy"): "ussy",
    ("CPU-07", "MAX us+sy"): "ussy",
    ("CPU-08", "AVG remote"): "remote",
    ("CPU-09", "ilcs ratio"): "ilcs",
    ("MEM-02", "virtual %"): "virtual_pct",
    ("MEM-06", "AVG paging"): "paging_rate",
    ("MEM-10", "% free"): "pool_free",
    ("NET-06", "retransmit %"): "retransmit",
    ("DSK-02", "free %"): "free_pct",
    ("DSK-10", "AVG serv ms"): "serv_ms",
    ("DSK-10", "AVG sqfull"): "sqfull",
    ("SEC-01", "minlen"): "minlen",
    ("VIO-09", "client load %"): "client_load",
}
_COUNTER_CHECKS = frozenset({"NET-03", "NET-04", "NET-05", "DSK-09", "DSK-11", "DSK-16", "DSK-18", "VIO-11", "VIO-12"})
# Objects that only say "this host" add nothing to a card title.
_GENERIC_OBJECTS = frozenset({"", "lpar", "host"})
_RULE_UNITS = {
    ("MEM-06", "AVG paging"): "pages/s",
    ("MEM-05", "size GB"): "GB",
    ("CPU-04", "EC headroom"): "cores",
    ("CPU-06", "AVG busy"): "%",
    ("CPU-06", "MIN app"): "cores",
    ("CPU-07", "AVG us+sy"): "%",
    ("CPU-07", "MAX us+sy"): "%",
    ("CPU-07", "AVG id+wa"): "%",
    ("CPU-07", "MIN id+wa"): "%",
    ("CPU-07", "AVG ec"): "%",
    ("CPU-07", "AVG b"): "threads",
    ("CPU-07", "AVG p"): "threads",
    ("CPU-07", "AVG w"): "threads",
    ("CPU-08", "AVG remote"): "%",
    ("CPU-08", "AVG home-remote"): "%",
}


def rule_metric_key(obj: str, attribute: str) -> str:
    """``/usr`` + ``%Used`` -> ``usr_used_percent``; ``LPAR`` + ``VP:EC`` -> ``vp_ec``."""
    import re

    words = attribute if str(obj or "").strip().lower() in _GENERIC_OBJECTS else f"{'root' if obj == '/' else obj} {attribute}"
    percent = "%" in words
    text = words.replace("%", " ").replace("+", " plus ").lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    if percent:
        text = f"{text}_percent"
    return text or "value"


def _rule_unit(check_id: str, item) -> str:
    if (check_id, item.attribute) in _RULE_UNITS:
        return _RULE_UNITS[(check_id, item.attribute)]
    if isinstance(item.value, bool) or not isinstance(item.value, (int, float)):
        return ""
    attribute = item.attribute
    if "%" in attribute or "ratio" in attribute.lower() and "%" in (item.band or ""):
        return "%"
    if attribute.lower().endswith(" ms"):
        return "ms"
    if attribute.lower().endswith(" gb"):
        return "GB"
    if check_id in _COUNTER_CHECKS:
        return "count"
    return ""


def _rule_tiles(check_id: str, item, config) -> dict:
    """Moderate and Critical boundaries for a numeric issue, from the rulebook."""
    from services.shared.assessment.catalog import BY_ID

    if isinstance(item.value, bool) or not isinstance(item.value, (int, float)):
        return {}
    spec = BY_ID.get(check_id) or {}
    if check_id in _COUNTER_CHECKS:
        moderate, critical = config.counter_bounds(check_id)
        return {"threshold_warning": moderate, "threshold_critical": critical, "threshold_direction": "above"}
    wanted = _RULE_THRESHOLDS.get((check_id, item.attribute))
    for band in spec.get("thresholds") or []:
        if band["key"] != wanted:
            continue
        moderate = config.boundary(check_id, band["key"], "moderate", band.get("moderate"))
        critical = config.boundary(check_id, band["key"], "critical", band.get("critical"))
        if moderate is None and critical is None:
            return {}
        out = {"threshold_direction": band.get("direction", "above")}
        if moderate is not None:
            out["threshold_warning"] = moderate
        if critical is not None:
            out["threshold_critical"] = critical
        return out
    return {}


def rule_metric(check_id: str, item, config) -> dict[str, Any]:
    """A rulebook issue as a Performance-page metric. The rulebook grade stays authoritative."""
    from services.shared.health_scoring import band_score

    label = f"{item.object} {item.attribute}".strip() if str(item.object or "").strip().lower() not in _GENERIC_OBJECTS else item.attribute
    record = {
        "label": label,
        "value": item.value,
        "unit": _rule_unit(check_id, item),
        "severity": item.grade.value.lower(),
        "grade": item.grade.value,
        "band": item.band,
        "resource": item.object,
        "check_id": check_id,
        "recommendation": item.action,
        "source": "rulebook",
    }
    score = band_score(item.grade.value) if item.grade is not Grade.INFO else None
    if score is not None:
        record["score"] = score
    record.update(_rule_tiles(check_id, item, config))
    return record


def _merge_capture_metrics(categories: dict[str, dict], assessment: Assessment) -> None:
    """Add the named capture figures (idle_percent, read_latency_ms ...) to each category."""
    from services.shared.assessment.capture_metrics import extract_capture_metrics

    sections = getattr(assessment, "sections", None) or {}
    if not sections:
        return
    found = extract_capture_metrics(sections, assessment.visible(), assessment.config.fail_grades)
    for key, metrics in found.items():
        bucket = categories.setdefault(key, {
            "label": key,
            "status": "not_assessed",
            "coverage": "none",
            "rulebook_grade": Grade.NOT_COLLECTED.value,
            "metrics": {},
            "findings": [],
        })
        if bucket.get("coverage") == "none":
            bucket["coverage"] = "metrics"
        if bucket.get("status") == "not_assessed":
            # No rulebook check graded this area (an LPAR with no VIOS checks).
            # Its measured figures still say how it is doing.
            from services.shared.health_scoring import worst_severity

            graded = [m.get("severity") for m in metrics.values() if m.get("severity") in ("healthy", "low", "warning", "critical")]
            if graded:
                worst = worst_severity([g for g in graded if g != "low"]) if any(g != "low" for g in graded) else "low"
                if worst == "healthy" and "low" in graded:
                    worst = "low"
                bucket["status"] = worst
        # Named figures first, then the rulebook cards, the order the JSON archive uses.
        bucket["metrics"] = {**metrics, **{k: v for k, v in bucket["metrics"].items() if k not in metrics}}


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
            if item.grade is not Grade.NOT_COLLECTED
            and not (item.grade is Grade.INFO and not check.info_only)
        ]
        for item in shown:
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
            if (check.check_id, item.attribute) in _COVERED_BY_CAPTURE:
                continue
            # Pass values are kept too. Dropping them left CPU with no cards at
            # all while every CPU check had a measured value. Several objects can
            # report the same attribute (errpt entries, filesystems), so the key
            # carries the object, and the worst grade for a key wins.
            metric_key = rule_metric_key(item.object, item.attribute)
            current = bucket["metrics"].get(metric_key)
            if current is not None and _GRADE_RANK.get(current.get("grade"), 0) > _GRADE_RANK.get(item.grade.value, 0):
                continue
            bucket["metrics"][metric_key] = rule_metric(check.check_id, item, assessment.config)
    _merge_capture_metrics(categories, assessment)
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
        "capture_metrics": CAPTURE_METRICS_VERSION,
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
