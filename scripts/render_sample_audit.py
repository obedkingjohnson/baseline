"""Render the health-audit PDF from the multi-system demo estate. No database."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import DictLoader, Environment

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "services" / "report-service"))

from app.services.report_document import BASE, EXECUTIVE, fix_for, metric_label, why_for  # noqa: E402
from services.shared.health_scoring import health_grade_label  # noqa: E402


def row(asset, metric, value, unit, severity, warning, critical):
    threshold = critical if severity == "critical" else warning
    return {
        "asset": asset, "metric": metric_label(metric), "metric_key": metric,
        "value": value, "unit": unit, "severity": severity,
        "threshold": threshold, "why": why_for(metric), "fix": fix_for(metric),
    }


FINDINGS = {
    "critical": [
        row("aix-lab-01", "paging_space_used_percent", 94, "%", "critical", 80, 90),
        row("aix-lab-01", "capacity_percent", 93, "%", "critical", 80, 90),
        row("p740-db-01", "memory_used_percent", 97, "%", "critical", 85, 95),
    ],
    "moderate": [
        row("aix-lab-01", "utilization_percent", 86, "%", "moderate", 80, 90),
        row("p730-app-02", "read_latency_ms", 28, "ms", "moderate", 15, 30),
        row("p740-db-01", "failed_paths", 1, "count", "moderate", 1, 2),
    ],
    "low": [
        row("p740-mq-01", "error_percent", 1.4, "%", "low", 1, 5),
    ],
}

PASSING = [
    row("vios-01", "utilization_percent", 18, "%", "pass", 80, 90),
    row("vios-01", "memory_used_percent", 41, "%", "pass", 85, 95),
    row("p730-app-02", "utilization_percent", 44, "%", "pass", 80, 90),
    row("p740-mq-01", "utilization_percent", 33, "%", "pass", 80, 90),
    row("e870-batch-01", "utilization_percent", 22, "%", "pass", 80, 90),
    row("e870-batch-01", "paging_space_used_percent", 12, "%", "pass", 80, 90),
    row("p740-db-01", "capacity_percent", 61, "%", "pass", 80, 90),
    row("aix-lab-01", "memory_used_percent", 62, "%", "pass", 85, 95),
]

ASSETS = [
    {"hostname": "aix-lab-01", "os_version": "AIX 7.2", "score": 41, "status": "critical", "generated_at": "04 Dec 2026 09:10 UTC"},
    {"hostname": "p740-db-01", "os_version": "AIX 7.3", "score": 52, "status": "critical", "generated_at": "04 Dec 2026 09:12 UTC"},
    {"hostname": "p730-app-02", "os_version": "AIX 7.3", "score": 68, "status": "moderate", "generated_at": "04 Dec 2026 09:14 UTC"},
    {"hostname": "p740-mq-01", "os_version": "AIX 7.2", "score": 81, "status": "low", "generated_at": "04 Dec 2026 09:16 UTC"},
    {"hostname": "e870-batch-01", "os_version": "AIX 7.3", "score": 94, "status": "pass", "generated_at": "04 Dec 2026 09:18 UTC"},
    {"hostname": "vios-01", "os_version": "VIOS 3.1", "score": 96, "status": "pass", "generated_at": "04 Dec 2026 09:20 UTC"},
]

NARRATIVE = (
    "aix-lab-01 is the worst system in Harbour Trust, score 41, grade Critical, because paging space used is 94%. "
    "p740-db-01 at Meridian Bank is next at 52, grade Critical, with memory used at 97%. "
    "p730-app-02 is Moderate at 68 after read latency of 28 ms. "
    "2 of 6 analysed systems are grade Pass. 3 critical and 3 moderate findings are in this report. "
    "4 alerts are still open, two of them on aix-lab-01."
)


def main() -> None:
    env = Environment(loader=DictLoader({"base": BASE, "executive": EXECUTIVE}), autoescape=True)
    env.filters["grade_label"] = lambda value: health_grade_label(value)
    env.filters["alert_label"] = lambda value: health_grade_label(value)
    counts = {"Critical": 2, "Moderate": 1, "Low": 1, "Pass": 2}
    total = sum(counts.values())
    data = {
        "health_score": 41,
        "effective_status": "critical",
        "analysed_assets": 6,
        "total_assets": 6,
        "critical_findings": 3,
        "open_alerts": 4,
        "executive_narrative": NARRATIVE,
        "assets": ASSETS,
        "findings_by_grade": FINDINGS,
        "passing_checks": PASSING,
        "grade_distribution": [
            {"label": label, "count": count, "percent": round(count * 100 / total)}
            for label, count in counts.items()
        ],
    }
    html = env.get_template("executive").render(
        title="Health audit",
        product_name="Baseline",
        brand_logo="",
        brand_css="",
        client_name="Harbour Trust",
        date_range={"start": "04 Nov 2026", "end": "04 Dec 2026"},
        data=data,
        generated_at=datetime.now(timezone.utc).strftime("%d %b %Y"),
    )
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/baseline-audit.html")
    out.write_text(html, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
