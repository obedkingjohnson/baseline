"""Render the health-audit PDF from the multi-system demo estate. No database."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import DictLoader, Environment

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "services" / "report-service"))

from app.services.report_document import BASE, EXECUTIVE, check_for, fix_for, fix_parts, metric_label, why_for  # noqa: E402
from services.shared.health_scoring import health_grade_label  # noqa: E402


def row(asset, metric, value, unit, severity, warning, critical):
    threshold = critical if severity == "critical" else warning
    return {
        "asset": asset, "metric": metric_label(metric), "metric_key": metric,
        "value": value, "unit": unit, "severity": severity,
        "threshold": threshold, "why": why_for(metric), "fix": fix_for(metric),
        "fix_text": fix_parts(metric)[0], "fix_cmd": fix_parts(metric)[1], "confirm": check_for(metric),
    }


FINDINGS = {
    "critical": [
        row("aix-lab-01", "paging_space_used_percent", 94, "%", "critical", 80, 90),
        row("aix-lab-01", "capacity_percent", 93, "%", "critical", 80, 90),
    ],
    "moderate": [
        row("aix-lab-01", "utilization_percent", 86, "%", "moderate", 80, 90),
        row("p730-app-02", "read_latency_ms", 28, "ms", "moderate", 15, 30),
    ],
    "low": [],
}

PASSING = [
    row("vios-01", "utilization_percent", 18, "%", "pass", 80, 90),
    row("vios-01", "memory_used_percent", 41, "%", "pass", 85, 95),
    row("p730-app-02", "utilization_percent", 44, "%", "pass", 80, 90),
    row("aix-lab-01", "memory_used_percent", 62, "%", "pass", 85, 95),
]

ASSETS = [
    {"hostname": "aix-lab-01", "os_version": "AIX 7.2", "score": 39, "status": "critical", "generated_at": "04 Dec 2026 09:10 UTC"},
    {"hostname": "p730-app-02", "os_version": "AIX 7.3", "score": 68, "status": "moderate", "generated_at": "04 Dec 2026 09:14 UTC"},
    {"hostname": "vios-01", "os_version": "VIOS 3.1", "score": 96, "status": "pass", "generated_at": "04 Dec 2026 09:20 UTC"},
]

NARRATIVE = (
    "aix-lab-01 is the worst system at Harbour Trust, score 39, grade Critical, because paging space used is 94%. "
    "p730-app-02 is next at 68, grade Moderate, after read latency of 28 ms. "
    "vios-01 is grade Pass at 96. "
    "1 of 3 analysed systems is grade Pass. 2 critical and 2 moderate findings are in this report. "
    "3 alerts are still open, two of them on aix-lab-01."
)


def main() -> None:
    env = Environment(loader=DictLoader({"base": BASE, "executive": EXECUTIVE}), autoescape=True)
    env.filters["grade_label"] = lambda value: health_grade_label(value)
    env.filters["alert_label"] = lambda value: health_grade_label(value)
    counts = {"critical": ("Critical", 1), "moderate": ("Moderate", 1), "low": ("Low", 0), "pass": ("Pass", 1)}
    total = sum(count for _, count in counts.values()) or 1
    data = {
        "health_score": 39,
        "effective_status": "critical",
        "analysed_assets": 3,
        "total_assets": 3,
        "critical_findings": 2,
        "open_alerts": 3,
        "executive_narrative": NARRATIVE,
        "assets": ASSETS,
        "findings_by_grade": FINDINGS,
        "passing_checks": PASSING,
        "grade_distribution": [
            {"key": key, "label": label, "count": count, "percent": round(count * 100 / total)}
            for key, (label, count) in counts.items()
        ],
    }
    import base64
    light = (ROOT / "services" / "shared" / "brand" / "logo-dark.svg").read_bytes()
    ink = (ROOT / "services" / "shared" / "brand" / "logo-ink.svg").read_bytes()
    html = env.get_template("executive").render(
        title="Health audit",
        product_name="Baseline",
        brand_logo="data:image/svg+xml;base64," + base64.b64encode(light).decode(),
        cover_logo="data:image/svg+xml;base64," + base64.b64encode(ink).decode(),
        brand_css="",
        client_name="Harbour Trust",
        period_label="Period",
        period_text="04 Nov 2026 to 04 Dec 2026",
        requested_by="Ada Mensah",
        date_range={"start": "04 Nov 2026", "end": "04 Dec 2026"},
        data=data,
        generated_at=datetime.now(timezone.utc).strftime("%d %b %Y"),
    )
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/baseline-audit.html")
    out.write_text(html, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
