"""Apply Baseline threshold policy to normalized schema-v2 metrics.

Policy precedence for an automated analysis (no end-user session available):
  asset override in the asset tenant -> global asset override ->
  tenant system default -> global system default -> collector supplied threshold.

Metric rules default to ``direction=above`` (higher value is worse). The
headline score is the worst evaluated metric. Pass, Low, Moderate and
Critical compare that number with the health score gates and do not move it.
"""
from __future__ import annotations

from typing import Any

from services.shared.health_catalog import INVENTORY_METRICS, canonical_categories, normalize_category_key, remediation_for
from services.shared.health_scoring import (
    DEFAULT_CRITICAL_BELOW,
    DEFAULT_LOW_BELOW,
    DEFAULT_WARNING_BELOW,
    band_score,
    canonical_severity,
    classify,
    contribution_score,
    grade_from_metric_or_finding,
    grade_word,
    matched_finding,
    metric_score,
    order_thresholds,
    severity_for_grade,
    severity_for_score,
    worst_severity,
)
from services.shared.threshold_policy import resolve_policy


# Kept for callers that still import the set. Inventory metrics are informational.
NON_THRESHOLD_METRICS = set(INVENTORY_METRICS)

_CLEARED_FIELDS = (
    "threshold_warning",
    "threshold_critical",
    "threshold_direction",
    "threshold_source",
    "score",
)


_EVALUATOR_SOURCE = {
    "asset_override": "asset_override",
    "tenant_default": "system_default",
    "global_default": "system_default",
    "unset": "collector",
}


async def get_effective_thresholds(
    session: Any,
    *,
    asset_id: str,
    tenant_id: str | None,
    system_type: str,
    os_version: str | None = None,
) -> dict:
    """Same lookup the Thresholds tab uses. ``source`` stays the historical label."""
    resolved = await resolve_policy(
        session, asset_id=asset_id, tenant_id=tenant_id, system_type=system_type, os_version=os_version,
    )
    return {
        "overall_low_score": resolved.get("overall_low_score", DEFAULT_LOW_BELOW),
        "overall_warning_score": resolved["overall_warning_score"],
        "overall_critical_score": resolved["overall_critical_score"],
        "metrics": resolved["metrics"],
        "source": _EVALUATOR_SOURCE.get(resolved["source"], "collector"),
        "policy_source": resolved["source"],
    }


def _unit_suffix(metric: dict) -> str:
    unit = metric.get("unit") or ""
    return f" {unit}" if unit else ""


def _check(finding: dict) -> dict:
    return {
        "check_name": finding.get("metric") or finding.get("type", "finding"),
        "status": finding.get("severity", "healthy"),
        "score": finding.get("metric_score"),
        "message": finding.get("message", ""),
        "details": {
            k: finding.get(k)
            for k in ("category", "metric", "resource", "value", "unit", "threshold_warning", "threshold_critical", "threshold_direction")
            if finding.get(k) is not None
        },
    }


def _breach(category_key: str, metric_key: str, metric: dict, severity: str, value: float, score: float, warning: float, critical: float, direction: str) -> dict:
    op = "below" if direction == "below" else "above"
    label = metric_key.replace("_", " ").title()
    return {
        "type": "metric_threshold_breach",
        "category": category_key,
        "metric": metric_key,
        "resource": metric.get("resource"),
        "severity": severity,
        "value": value,
        "unit": metric.get("unit", ""),
        "metric_score": score,
        "threshold_warning": warning,
        "threshold_critical": critical,
        "threshold_direction": direction,
        "message": f"{label} is {value:g}{_unit_suffix(metric)}, {op} the {grade_word(severity)} threshold.",
    }


def _status_with_low(values: list[str]) -> str:
    """Keep Low when nothing is Moderate or Critical. Low still passes the score."""
    base = worst_severity([item for item in values if str(item).lower() != "low"])
    if base in ("critical", "warning"):
        return base
    if any(str(item).lower() == "low" for item in values):
        return "low"
    return base


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _format_value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, (dict, list)):
        return "collected"
    return str(value)


def apply_thresholds(result: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    parsed = result.setdefault("parsed_metrics", {})
    categories = canonical_categories(parsed.get("categories", {}) or {})
    parsed["categories"] = categories
    configured = policy.get("metrics", {})
    low_gate = float(policy.get("overall_low_score", DEFAULT_LOW_BELOW))
    warn_gate = float(policy.get("overall_warning_score", DEFAULT_WARNING_BELOW))
    crit_gate = float(policy.get("overall_critical_score", DEFAULT_CRITICAL_BELOW))
    source = policy.get("source", "collector")

    findings: list[dict] = []
    health_checks: list[dict] = []
    scored: list[float] = []
    evidence: list[str] = []
    handled: set[tuple[str, str]] = set()
    raw_findings = result.get("findings") or []
    source_findings = [item for item in raw_findings if isinstance(item, dict)] if isinstance(raw_findings, list) else []
    consumed_ids: set[int] = set()
    metric_severities: dict[str, list[str]] = {}
    category_findings: dict[str, list[dict]] = {}

    for category_key, category in categories.items():
        if not isinstance(category, dict):
            continue
        metric_severities[category_key] = []
        category_findings[category_key] = []
        metrics = category.get("metrics") if isinstance(category.get("metrics"), dict) else {}
        category["metrics"] = metrics
        for metric_key, raw in list(metrics.items()):
            if not isinstance(raw, dict):
                raw = {"value": raw, "severity": "not_assessed"}
                metrics[metric_key] = raw
            metric = raw
            handled.add((category_key, metric_key))
            matched = matched_finding(source_findings, category_key, str(metric_key))
            if matched is not None:
                consumed_ids.add(id(matched))
            if metric_key in NON_THRESHOLD_METRICS:
                for field in _CLEARED_FIELDS:
                    metric.pop(field, None)
                metric["severity"] = "informational"
                metric["assessment"] = "informational"
                continue

            cfg = configured.get((category_key, metric_key)) or {}
            if cfg.get("enabled", True) is False:
                metric["severity"] = "not_assessed"
                metric.pop("score", None)
                continue

            number = _as_number(metric.get("value"))
            warning = cfg.get("warning_threshold", metric.get("threshold_warning"))
            critical = cfg.get("critical_threshold", metric.get("threshold_critical"))
            low = cfg.get("low_threshold", metric.get("threshold_low"))
            direction = cfg.get("direction", metric.get("threshold_direction") or "above")
            direction = direction if direction in ("above", "below") else "above"
            if number is None or warning is None or critical is None:
                # Keep the collector grade. A missing threshold must not turn a
                # Moderate check into an unscored Pass. A stored not_assessed
                # severity also must not hide the grade on the metric or its check.
                grade = grade_from_metric_or_finding(metric, matched)
                severity = severity_for_grade(grade)
                metric["severity"] = severity
                existing = metric.get("score")
                if isinstance(existing, bool) or not isinstance(existing, (int, float)):
                    band = band_score(severity)
                    if band is not None:
                        metric["score"] = band
                contribution = contribution_score(metric)
                if contribution is not None:
                    scored.append(contribution)
                if severity in ("warning", "critical", "healthy", "low"):
                    metric_severities[category_key].append(severity)
                if severity in ("warning", "critical"):
                    evidence.append(severity)
                    shown = _format_value(metric.get("value"))
                    advice = remediation_for(metric_key, metric.get("recommendation") or metric.get("remediation"))
                    message = metric.get("message") or (
                        f"{metric_key.replace('_', ' ').title()} is {shown}{_unit_suffix(metric)} and is {grade_word(severity)}."
                    )
                    if advice and advice not in message:
                        message = f"{message} {advice}"
                    finding = {
                        "type": "metric_threshold_breach",
                        "category": category_key,
                        "metric": metric_key,
                        "resource": metric.get("resource"),
                        "severity": severity,
                        "value": metric.get("value"),
                        "unit": metric.get("unit", ""),
                        "metric_score": metric.get("score"),
                        "message": message,
                        "recommendation": advice or None,
                    }
                    findings.append(finding)
                    category_findings[category_key].append(finding)
                    health_checks.append(_check(finding))
                continue

            warning, critical = order_thresholds(float(warning), float(critical), direction)
            value = number
            low_value = float(low) if isinstance(low, (int, float)) and not isinstance(low, bool) else None
            severity = classify(value, warning, critical, direction, low_value)
            score = metric_score(value, warning, critical, direction)
            metric.update({
                "severity": severity,
                "score": score,
                "threshold_warning": warning,
                "threshold_critical": critical,
                "threshold_low": low_value,
                "threshold_direction": direction,
                "threshold_source": cfg.get("origin") or source,
            })
            metric_severities[category_key].append(severity)
            scored.append(score)
            label = metric_key.replace("_", " ").title()
            if severity in ("warning", "critical"):
                evidence.append(severity)
                finding = _breach(category_key, metric_key, metric, severity, value, score, warning, critical, direction)
                advice = remediation_for(metric_key, metric.get("recommendation"))
                if advice:
                    finding["recommendation"] = advice
                    finding["message"] = f"{finding['message']} {advice}"
                findings.append(finding)
                category_findings[category_key].append(finding)
                health_checks.append(_check(finding))
            else:
                check_severity = "low" if severity == "low" else "healthy"
                check = _check({
                    "metric": metric_key,
                    "type": "metric",
                    "severity": check_severity,
                    "metric_score": score,
                    "category": category_key,
                    "resource": metric.get("resource"),
                    "value": value,
                    "unit": metric.get("unit", ""),
                    "threshold_warning": warning,
                    "threshold_critical": critical,
                    "threshold_direction": direction,
                    "message": f"{label} is {value:g}{_unit_suffix(metric)}, within the {grade_word(severity)} range.",
                })
                health_checks.append(check)
                if severity == "low":
                    category_findings[category_key].append({
                        "category": category_key,
                        "metric": metric_key,
                        "severity": "low",
                        "value": value,
                        "unit": metric.get("unit", ""),
                        "message": check["message"],
                    })

    for source_finding in result.get("findings", []) or []:
        if not isinstance(source_finding, dict) or id(source_finding) in consumed_ids:
            continue
        canon = normalize_category_key(source_finding.get("category"))
        metric_name = source_finding.get("metric")
        key = (canon, metric_name)
        if key[0] and key[1] and key in handled:
            continue
        severity = canonical_severity(source_finding.get("severity"))
        if severity not in ("warning", "critical"):
            continue
        kept = {**source_finding, "severity": severity}
        if canon:
            kept["category"] = canon
        if kept.get("metric_score") is None:
            band = band_score(severity)
            if band is not None:
                kept["metric_score"] = band
        contribution = contribution_score({"score": kept.get("metric_score"), "severity": severity})
        if contribution is not None:
            scored.append(contribution)
        findings.append(kept)
        evidence.append(severity)
        health_checks.append(_check(kept))
        if canon:
            categories.setdefault(canon, {"metrics": {}, "status": "not_assessed", "coverage": "findings", "findings": []})
            metric_severities.setdefault(canon, []).append(severity)
            category_findings.setdefault(canon, []).append(kept)

    for category_key, category in categories.items():
        if not isinstance(category, dict):
            continue
        category["findings"] = category_findings.get(category_key, [])
        category["status"] = _status_with_low(metric_severities.get(category_key, []))

    raw_score = min(scored) if scored else 100.0
    score = max(0.0, min(100.0, float(raw_score)))
    effective = severity_for_score(score, warn_gate, crit_gate, low_gate)
    if not scored and not evidence:
        effective = "healthy"

    if effective in ("warning", "critical") and worst_severity(evidence) not in ("warning", "critical"):
        overall = {
            "type": "overall_health_score",
            "category": "overall",
            "metric": "overall_health_score",
            "severity": effective,
            "value": round(score, 1),
            "unit": "score",
            "metric_score": round(score, 1),
            "threshold_warning": warn_gate,
            "threshold_critical": crit_gate,
            "threshold_direction": "below",
            "message": f"Overall health score is {score:g}; {grade_word(effective)} applies below the configured minimum score.",
        }
        findings.append(overall)
        health_checks.append(_check(overall))

    result["findings"] = findings
    result["health_checks"] = health_checks
    result["overall_health_score"] = int(round(score))
    result["overall_status"] = effective
    parsed["overall_status"] = effective
    parsed["overall_health_score"] = result["overall_health_score"]
    parsed["overall_score_evaluation"] = {
        "score": result["overall_health_score"],
        "severity": effective,
        "low_below": low_gate,
        "warning_below": warn_gate,
        "critical_below": crit_gate,
        "threshold_source": source,
    }
    parsed["threshold_policy"] = {
        "source": source,
        "overall_low_score": low_gate,
        "overall_warning_score": warn_gate,
        "overall_critical_score": crit_gate,
    }

    for group in parsed.get("groups", []) or []:
        name = normalize_category_key(group.get("group_name"))
        if name:
            group["group_name"] = name
        cat = categories.get(name)
        if not cat:
            continue
        group["severity"] = cat.get("status", group.get("severity"))
        for row in group.get("metrics", []) or []:
            metric = (cat.get("metrics", {}) or {}).get(row.get("metric_name"))
            if not metric:
                continue
            row.update({
                k: metric.get(k)
                for k in ("severity", "score", "threshold_warning", "threshold_critical", "threshold_direction")
                if metric.get(k) is not None
            })
    return result
