"""One scoring contract for metric health, overall scores, and severity.

A metric value is classified from its own thresholds. ``metric_score`` places
that metric in a 0-100 band so a critical metric does not display 100.

The headline number is the worst included metric score. It is not pulled
down to ``gate - 1`` when the gates change. Pass, Low, Moderate and Critical
come from comparing that number with the health score gates:

- score < critical_below → Critical
- score < moderate_below → Moderate
- score < low_below → Low
- score >= low_below → Pass
"""
from __future__ import annotations

DEFAULT_LOW_BELOW = 85.0
DEFAULT_WARNING_BELOW = 70.0
DEFAULT_CRITICAL_BELOW = 40.0

_HEALTH_RANK = {"critical": 0, "warning": 1, "healthy": 2}


def canonical_severity(value: object) -> str:
    """Map collector and legacy labels onto one vocabulary.

    Returns one of: critical, warning, healthy, informational, not_assessed.
    ``high`` is warning. Informational evidence is not a health breach.
    Score bands still use this 3-step vocabulary. Charts and badges use
    ``health_grade``, which keeps Low separate from Pass.
    """
    text = str(value or "").strip().lower().replace("-", " ").replace("_", " ")
    text = " ".join(text.split())
    if text in {"critical", "failed", "failure", "error", "severe"}:
        return "critical"
    if text in {"warning", "warn", "degraded", "high", "moderate"}:
        return "warning"
    if text in {"healthy", "passed", "pass", "ok", "online", "success", "low"}:
        return "healthy"
    if text in {"info", "information", "informational"}:
        return "informational"
    return "not_assessed"


_GRADE_LABELS = {
    "critical": "Critical",
    "moderate": "Moderate",
    "low": "Low",
    "pass": "Pass",
}


def health_grade(value: object) -> str:
    """Map a stored status or rulebook grade onto the four diagnostic grades.

    Legacy ``warning`` becomes Moderate. Legacy ``healthy`` and ``ok`` become
    Pass. Low stays Low. Returns critical, moderate, low, pass, or not_assessed.
    """
    text = str(value or "").strip().lower().replace("-", " ").replace("_", " ")
    text = " ".join(text.split())
    if text in {"critical", "failed", "failure", "error", "severe"}:
        return "critical"
    if text in {"moderate", "warning", "warn", "degraded", "high"}:
        return "moderate"
    if text == "low":
        return "low"
    if text in {"pass", "passed", "healthy", "ok", "success"}:
        return "pass"
    return "not_assessed"


def health_grade_from(status: object = None, rulebook_grade: object = None) -> str:
    """Prefer an explicit rulebook grade. Fall back to the legacy status."""
    if str(rulebook_grade or "").strip():
        graded = health_grade(rulebook_grade)
        if graded != "not_assessed":
            return graded
    return health_grade(status)


def health_grade_label(value: object, *, empty: str = "Not assessed") -> str:
    """Display label for a grade or a legacy status value."""
    grade = value if str(value or "") in _GRADE_LABELS else health_grade(value)
    if grade == "not_assessed":
        return empty
    return _GRADE_LABELS.get(str(grade), empty)


def worst_severity(values: list[str]) -> str:
    """Worst of healthy / warning / critical. Unassessed values are ignored."""
    ranked = [canonical_severity(v) for v in values]
    ranked = [v for v in ranked if v in _HEALTH_RANK]
    if not ranked:
        return "not_assessed"
    return min(ranked, key=lambda v: _HEALTH_RANK[v])


def _ordered_gates(warning_below: float, critical_below: float) -> tuple[float, float]:
    warning_below = float(warning_below)
    critical_below = float(critical_below)
    if critical_below > warning_below:
        return critical_below, warning_below
    return warning_below, critical_below


def severity_for_score(
    score: float,
    warning_below: float = DEFAULT_WARNING_BELOW,
    critical_below: float = DEFAULT_CRITICAL_BELOW,
    low_below: float | None = None,
) -> str:
    """Classify a 0-100 score against the health score gates.

    Without ``low_below`` the historical two bands apply: critical, warning,
    then healthy. With it, a score below Low and at or above Moderate is Low.
    The number itself is not changed.
    """
    score = float(score)
    if low_below is None:
        warning_below, critical_below = _ordered_gates(warning_below, critical_below)
        if score < critical_below:
            return "critical"
        if score < warning_below:
            return "warning"
        return "healthy"
    critical_below, warning_below, low_below = sorted(
        (float(critical_below), float(warning_below), float(low_below))
    )
    if score < critical_below:
        return "critical"
    if score < warning_below:
        return "warning"
    if score < low_below:
        return "low"
    return "healthy"


def align_score(
    score: float,
    severity: str,
    warning_below: float = DEFAULT_WARNING_BELOW,
    critical_below: float = DEFAULT_CRITICAL_BELOW,
) -> float:
    """Keep a metric-derived score inside 0-100.

    Gates classify the headline. They do not pull the number down to
    ``threshold - 1`` to match a metric grade.
    """
    del severity, warning_below, critical_below
    return max(0.0, min(100.0, float(score)))


def order_thresholds(warning: float, critical: float, direction: str = "above") -> tuple[float, float]:
    """Put the worse boundary on the critical threshold.

    For ``above``, critical must be the higher number. For ``below``, critical
    must be the lower number. Swapped user input is corrected before scoring.
    """
    warning = float(warning)
    critical = float(critical)
    direction = direction if direction in ("above", "below") else "above"
    if direction == "below":
        if critical > warning:
            return critical, warning
    elif critical < warning:
        return critical, warning
    return warning, critical


def classify(value: float, warning: float, critical: float, direction: str = "above", low: float | None = None) -> str:
    """Classify a metric. ``low`` is optional and sits on the healthy side of warning.

    For ``above``, Low is ``low <= value < warning``. For ``below``, Low is
    ``warning < value <= low``. Missing ``low`` keeps the historical two bands.
    """
    direction = direction if direction in ("above", "below") else "above"
    warning, critical = order_thresholds(warning, critical, direction)
    value = float(value)
    if direction == "below":
        if value <= critical:
            return "critical"
        if value <= warning:
            return "warning"
        if low is not None and value <= float(low):
            return "low"
        return "healthy"
    if value >= critical:
        return "critical"
    if value >= warning:
        return "warning"
    if low is not None and value >= float(low):
        return "low"
    return "healthy"


# Fixed bands for a check that has a grade but no numeric metric score.
# These are not ``gate - 1``. Gates classify the headline afterwards.
_BAND_SCORE = {"critical": 39.0, "moderate": 69.0, "low": 84.0, "pass": 100.0}


def band_score(severity: object) -> float | None:
    """Score inside the grade's band when a check has no numeric score."""
    return _BAND_SCORE.get(health_grade(severity))


def _numeric_score(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def contribution_score(metric: dict | None) -> float | None:
    """Worst signal for one metric.

    A stored numeric score wins. A Moderate or Critical grade with no number
    still counts, using the band above, so the headline cannot stay at 100
    while the check is a breach.
    """
    if not isinstance(metric, dict):
        return None
    numeric = _numeric_score(metric.get("score"))
    if numeric is not None:
        return numeric
    return band_score(metric.get("severity") or metric.get("status") or metric.get("grade"))


def grade_word(severity: object) -> str:
    """default rulebook label for a stored severity. Warning is Moderate."""
    text = canonical_severity(severity)
    if str(severity or "").strip().lower() == "low":
        return "Low"
    if text == "critical":
        return "Critical"
    if text == "warning":
        return "Moderate"
    if text == "healthy":
        return "Pass"
    return "Pass"


def metric_score(value: float, warning: float, critical: float, direction: str = "above") -> float:
    """0-100 score that always sits in the band returned by ``classify``."""
    direction = direction if direction in ("above", "below") else "above"
    severity = classify(value, warning, critical, direction)
    warning, critical = order_thresholds(warning, critical, direction)
    value = float(value)
    if direction == "below":
        value, warning, critical = -value, -warning, -critical
        if critical < warning:
            warning, critical = critical, warning

    if severity == "healthy":
        distance = warning - value
        span = max(abs(warning), 1.0)
        if distance <= 0:
            return 70.0
        ratio = min(1.0, distance / span)
        return round(70.0 + ratio * 30.0, 1)

    if severity == "warning":
        span = critical - warning
        if span <= 0:
            return 40.0
        ratio = min(1.0, max(0.0, (value - warning) / span))
        return round(69.0 - ratio * 29.0, 1)

    over = max(0.0, (value - critical) / max(abs(critical), 1.0))
    return round(max(0.0, 39.0 * (1.0 - min(over, 1.0))), 1)


# UI threshold keys are stored uppercased. Match the specific type the
# settings screen saves, rather than the raw collector OS string.
_SYSTEM_TYPE_NEEDLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("AIX", ("AIX",)),
    ("RHEL", ("RHEL", "RED HAT", "REDHAT")),
    ("UBUNTU", ("UBUNTU",)),
    ("CENTOS", ("CENTOS",)),
    ("DEBIAN", ("DEBIAN",)),
    ("SUSE", ("SUSE", "SLES")),
    ("SAN_EMC", ("POWERSTORE", "VMAX", "EMC")),
    ("SAN_NETAPP", ("NETAPP", "ONTAP")),
    ("SAN_IBM", ("FLASHSYSTEM", "DS8000")),
    ("SAN_HPE", ("3PAR", "NIMBLE", "PRIMERA")),
    ("NETWORK", ("CISCO", "JUNIPER", "JUNOS", "FORTINET", "FORTIOS", "PALO ALTO", "PAN-OS", "PANOS")),
)


def resolve_system_type(*parts: str | None) -> str:
    """Pick the settings key for a host from its OS name and version text."""
    blob = " ".join(str(part) for part in parts if part).upper()
    for key, needles in _SYSTEM_TYPE_NEEDLES:
        if any(needle in blob for needle in needles):
            return key
    token = blob.strip().split(" ", 1)[0] if blob.strip() else ""
    return token or "AIX"


def system_type_candidates(*parts: str | None) -> list[str]:
    """Resolved settings key first, then the raw OS token if it differs."""
    resolved = resolve_system_type(*parts)
    raw = " ".join(str(part) for part in parts if part).strip().upper().split(" ", 1)[0] if any(parts) else ""
    keys: list[str] = []
    for key in (resolved, raw):
        if key and key not in keys:
            keys.append(key)
    return keys or ["AIX"]


def score_excluding(
    parsed: dict | None,
    excluded_categories: set[str] | list[str] | None = None,
    excluded_metrics: set[str] | list[str] | None = None,
    *,
    warning_below: float | None = None,
    critical_below: float | None = None,
    low_below: float | None = None,
) -> tuple[int | None, str]:
    """Recompute a legacy threshold headline without excluded categories or metrics.

    ``excluded_metrics`` entries are ``category:metric`` or a bare metric key.
    Inventory counters never count. A category that is excluded drops every
    metric inside it. The number is the worst remaining metric score, or the
    band for its grade when the collector did not store a number. The status
    is that number compared with the health score gates. The number is not
    pulled down to ``gate - 1``.
    """
    from services.shared.health_catalog import INVENTORY_METRICS, normalize_category_key

    categories_out = {str(item) for item in (excluded_categories or [])}
    metrics_out = {str(item) for item in (excluded_metrics or [])}
    payload = parsed if isinstance(parsed, dict) else {}
    evaluation = payload.get("overall_score_evaluation") if isinstance(payload.get("overall_score_evaluation"), dict) else {}
    warn_gate = float(warning_below if warning_below is not None else evaluation.get("warning_below", DEFAULT_WARNING_BELOW))
    crit_gate = float(critical_below if critical_below is not None else evaluation.get("critical_below", DEFAULT_CRITICAL_BELOW))
    low_gate = float(low_below if low_below is not None else evaluation.get("low_below", DEFAULT_LOW_BELOW))
    scores: list[float] = []
    seen: set[str] = set()

    def excluded_metric(key: str, metric_key: str, raw_key: str) -> bool:
        token = f"{key}:{metric_key}"
        if token in metrics_out or metric_key in metrics_out or f"{raw_key}:{metric_key}" in metrics_out:
            return True
        return any(item.endswith(f":{metric_key}") for item in metrics_out)

    for raw_key, category in (payload.get("categories") or {}).items():
        if not isinstance(category, dict):
            continue
        key = normalize_category_key(str(raw_key))
        if key in categories_out or str(raw_key) in categories_out:
            continue
        metrics = category.get("metrics") if isinstance(category.get("metrics"), dict) else {}
        for metric_key, metric in metrics.items():
            if metric_key in INVENTORY_METRICS:
                continue
            if excluded_metric(key, str(metric_key), str(raw_key)):
                continue
            number = contribution_score(metric if isinstance(metric, dict) else None)
            if number is None:
                continue
            seen.add(f"{key}:{metric_key}")
            scores.append(number)
    for check in payload.get("health_checks") or []:
        if not isinstance(check, dict):
            continue
        details = check.get("details") if isinstance(check.get("details"), dict) else {}
        raw_cat = details.get("category") or check.get("category")
        metric_key = str(details.get("metric") or check.get("metric") or check.get("check_name") or "")
        key = normalize_category_key(str(raw_cat)) if raw_cat else ""
        if key and (key in categories_out or str(raw_cat) in categories_out):
            continue
        if metric_key and (metric_key in INVENTORY_METRICS or excluded_metric(key, metric_key, str(raw_cat or ""))):
            continue
        token = f"{key}:{metric_key}" if key and metric_key else ""
        if token and token in seen:
            continue
        number = contribution_score({
            "score": check.get("score"),
            "severity": check.get("status") or check.get("severity"),
        })
        if number is None:
            continue
        if token:
            seen.add(token)
        scores.append(number)
    if not scores:
        return None, "not_assessed"
    raw_score = min(scores)
    rounded = int(round(max(0.0, min(100.0, raw_score))))
    return rounded, severity_for_score(rounded, warn_gate, crit_gate, low_gate)


def asset_score(
    parsed: dict | None,
    excluded_categories: set[str] | list[str] | None = None,
    excluded_metrics: set[str] | list[str] | None = None,
    stored_score: object = None,
    stored_status: object = None,
) -> tuple[int | None, str]:
    """Asset headline. Rulebook rows keep their stored score.

    JSON archives are recalculated from their own metrics with the asset's
    exclusions. The file's stored analysis score is not an input, so an
    exclusion cannot be written back onto that file.
    """
    payload = parsed if isinstance(parsed, dict) else {}
    assessment = payload.get("assessment") if isinstance(payload.get("assessment"), dict) else {}
    if assessment.get("score_model"):
        number = _numeric_score(stored_score)
        if number is None:
            return None, "not_assessed"
        return int(round(number)), str(stored_status or "not_assessed")
    return score_excluding(payload, excluded_categories, excluded_metrics)


def scoring_snapshot(parsed: dict | None) -> dict:
    """Compact metric grades the asset list uses to apply exclusions."""
    payload = parsed if isinstance(parsed, dict) else {}
    categories: dict = {}
    for raw_key, category in (payload.get("categories") or {}).items():
        if not isinstance(category, dict):
            continue
        metrics = category.get("metrics") if isinstance(category.get("metrics"), dict) else {}
        slim = {}
        for metric_key, metric in metrics.items():
            if not isinstance(metric, dict):
                continue
            slim[str(metric_key)] = {"score": metric.get("score"), "severity": metric.get("severity")}
        categories[str(raw_key)] = {"status": category.get("status"), "metrics": slim}
    evaluation = payload.get("overall_score_evaluation") if isinstance(payload.get("overall_score_evaluation"), dict) else {}
    assessment = payload.get("assessment") if isinstance(payload.get("assessment"), dict) else {}
    checks = []
    for check in payload.get("health_checks") or []:
        if not isinstance(check, dict):
            continue
        details = check.get("details") if isinstance(check.get("details"), dict) else {}
        checks.append({
            "check_name": check.get("check_name"),
            "status": check.get("status") or check.get("severity"),
            "score": check.get("score"),
            "details": {
                "category": details.get("category") or check.get("category"),
                "metric": details.get("metric") or check.get("metric"),
            },
        })
    snapshot = {"categories": categories, "health_checks": checks}
    if evaluation:
        snapshot["overall_score_evaluation"] = {
            "low_below": evaluation.get("low_below"),
            "warning_below": evaluation.get("warning_below"),
            "critical_below": evaluation.get("critical_below"),
        }
    if assessment.get("score_model"):
        snapshot["assessment"] = {"score_model": assessment.get("score_model")}
    return snapshot


_GENERIC_METRIC_TOKENS = {
    "finding", "metric", "metric_threshold_breach", "overall", "overall_health_score",
    "note", "info", "informational", "information", "warning", "critical", "moderate",
    "healthy", "pass", "passed", "low", "high", "unknown", "not_assessed", "not_collected",
}


def _metric_token(value: object) -> str:
    text = str(value or "").strip().lower().replace("-", " ").replace("_", " ")
    return "_".join(text.split())


def _metric_label(metric_key: str) -> str:
    return _metric_token(metric_key).replace("_", " ")


def _recognized_grade(value: object) -> str | None:
    """A real diagnostic grade, or informational. Unassessed values are ignored."""
    graded = health_grade(value)
    if graded != "not_assessed":
        return graded
    if canonical_severity(value) == "informational":
        return "informational"
    return None


def matched_finding(findings: list, category_key: str, metric_key: str) -> dict | None:
    """The health check for this metric.

    ``load_average_1m`` must not match ``load_average_15m``. Identity is exact,
    and a message matches only when it starts with the full metric label.
    """
    from services.shared.health_catalog import normalize_category_key

    label = _metric_label(metric_key)
    wanted = _metric_token(metric_key)
    by_message = None
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        raw_cat = finding.get("category")
        details = finding.get("details") if isinstance(finding.get("details"), dict) else {}
        if not raw_cat:
            raw_cat = details.get("category")
        if raw_cat:
            canon = normalize_category_key(str(raw_cat))
            if canon and canon != category_key:
                continue
        identities = [
            _metric_token(finding.get("metric")),
            _metric_token(details.get("metric")),
            _metric_token(finding.get("check_name")),
            _metric_token(finding.get("type")),
        ]
        if wanted and wanted not in _GENERIC_METRIC_TOKENS and wanted in identities:
            return finding
        message = " ".join(str(finding.get("message") or "").strip().lower().split())
        if label and (
            message == label
            or message.startswith(label + " ")
            or message.startswith(label + ",")
            or message.startswith(label + ":")
            or message.startswith(label + ".")
        ):
            by_message = by_message or finding
    return by_message


def grade_from_metric_or_finding(metric: dict | None, finding: dict | None) -> str:
    """Prefer the metric's own grade. A stored not_assessed severity falls through to the check."""
    record = metric if isinstance(metric, dict) else {}
    for value in (record.get("grade"), record.get("status"), record.get("severity")):
        found = _recognized_grade(value)
        if found:
            return found
    if finding:
        details = finding.get("details") if isinstance(finding.get("details"), dict) else {}
        for value in (finding.get("grade"), details.get("grade"), finding.get("severity"), finding.get("status")):
            found = _recognized_grade(value)
            if found:
                return found
    return "not_assessed"


def severity_for_grade(grade: str) -> str:
    if grade == "informational":
        return "informational"
    if grade == "low":
        return "low"
    if grade == "moderate":
        return "warning"
    if grade == "critical":
        return "critical"
    if grade == "pass":
        return "healthy"
    return "not_assessed"


def resolve_metric_severity(metric: dict | None, checks: list | None, category_key: str, metric_key: str) -> str:
    """Severity to show for a metric, including a grade that lives only on its health check."""
    findings = [item for item in (checks or []) if isinstance(item, dict)]
    grade = grade_from_metric_or_finding(metric, matched_finding(findings, category_key, metric_key))
    return severity_for_grade(grade)
