"""Report generation pipeline: DB-backed data gathering → HTML → PDF → MinIO.

Reports intentionally read the shared metadata database directly.  The previous
implementation called placeholder HTTP endpoints that do not exist in the
running services, swallowed those errors, and therefore produced valid PDFs
with almost no content.
"""
from __future__ import annotations

import io
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from jinja2 import DictLoader, Environment
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from weasyprint import HTML

from app.config import settings
from app.models.report import Report, ReportStatus, ReportTemplateType
from services.shared.branding import brand_css, branding_key, normalise_branding
from services.shared.health_catalog import CATEGORY_LABELS, canonical_categories, category_label, remediation_for
from services.shared.health_catalog import summarise_scores
from services.shared.health_scoring import canonical_severity, health_grade, health_grade_from, health_grade_label, resolve_metric_severity, severity_for_score

logger = logging.getLogger(__name__)

from app.services.report_document import BASE, EXECUTIVE, COMPLIANCE, CAPACITY, INCIDENT, CUSTOM, why_for, fix_for, fix_parts, check_for, metric_label

from app.services.builder import TEMPLATE as BUILDER  # noqa: E402

PERFORMANCE = r"""{% extends 'base' %}{% block content %}
<div class="grid"><div class="card"><div class="kpi-label">Health score</div><div class="kpi-value">{{ data.headline.score if data.headline.score is not none else '-' }}{% if data.headline.score is not none %}/100{% endif %}</div><div class="kpi-sub"><span class="badge {{ (data.headline.rulebook_grade or data.headline.severity)|lower }}">{{ data.headline.rulebook_grade or data.headline.severity|grade_label }}</span> · {% if data.headline.rulebook_grade %}collected checks, equal weight{% else %}score compared with the health score gates{% endif %}</div></div><div class="card"><div class="kpi-label">Machine ID</div><div class="kpi-value" style="font-size:11pt">{{ data.machine_id or '-' }}</div><div class="kpi-sub">{{ data.hostname }}</div></div><div class="card"><div class="kpi-label">Issues</div><div class="kpi-value">{{ data.issues|length }}</div><div class="kpi-sub">moderate or critical metrics</div></div><div class="card"><div class="kpi-label">Analyses</div><div class="kpi-value">{{ data.history|length }}</div><div class="kpi-sub">output files analysed</div></div></div>
<h2>Latest Evaluation</h2><table><tr><th>Asset</th><th>System</th><th>Output file generated</th><th>Status</th>{% if data.gates %}<th>Moderate below</th><th>Critical below</th>{% endif %}</tr><tr><td class="mono">{{ data.hostname }}</td><td>{{ data.os_version or '-' }}</td><td>{{ data.generated_at }}</td><td><span class="badge {{ (data.headline.rulebook_grade or data.headline.severity)|lower }}">{{ data.headline.rulebook_grade or data.headline.severity|grade_label }}</span></td>{% if data.gates %}<td>{{ data.gates.warning_below }}</td><td>{{ data.gates.critical_below }}</td>{% endif %}</tr></table>
<p class="small">The score is the worst included metric on the latest generated file. Pass, Low, Moderate and Critical compare that number with the health score gates, so changing a gate re-grades the same number.</p>
{% if data.history %}<h3>Health score history</h3><table><tr><th>Output file generated</th><th>Score</th><th>Status</th></tr>{% for h in data.history %}<tr><td>{{ h.generated_at }}</td><td>{{ h.score if h.score is not none else '-' }}</td><td><span class="badge {{ h.severity }}">{{ h.severity|replace('_', ' ') }}</span></td></tr>{% endfor %}</table>{% endif %}
{% for c in data.categories %}<h2>{{ c.label }} <span class="badge {{ c.status }}">{{ c.status|grade_label }}</span></h2>{% if c.metrics %}<table><tr><th>Metric</th><th>Value</th><th>Status</th><th>Score</th><th>Warning</th><th>Critical</th></tr>{% for m in c.metrics %}<tr><td>{{ m.label }}</td><td>{{ m.value }}{% if m.unit %} <span class="small">{{ m.unit }}</span>{% endif %}</td><td><span class="badge {{ m.severity }}">{{ m.severity|grade_label }}</span></td><td>{{ m.score if m.score is not none else '-' }}</td><td>{{ m.warning if m.warning is not none else '-' }}</td><td>{{ m.critical if m.critical is not none else '-' }}</td></tr>{% endfor %}</table>{% else %}<p class="muted">No data collected for this category.</p>{% endif %}{% endfor %}
{% if data.finding_messages %}<h2>Moderate, low and critical findings</h2>{% for f in data.finding_messages %}<div class="finding {{ f.severity }}"><strong>{{ f.category or 'Finding' }}:</strong> {{ f.message }}</div>{% endfor %}{% endif %}
<h2>Recommendations</h2>{% if data.recommendations %}{% for line in data.recommendations %}<div class="finding {{ line.severity }}"><strong>{{ line.category }}:</strong> {{ line.text }}</div>{% endfor %}{% else %}<div class="rec">No threshold-based performance issues are identified in the selected metrics.</div>{% endif %}
{% endblock %}"""

# Page exports (Health Analytics, Alerts, Audit Logs): the same rows the page
# exports as CSV, laid out as one branded table. Landscape so wide tables fit.
TABLE = r"""{% extends 'base' %}{% block content %}
{% set wide = data.columns|length > 12 %}<style>@page { size:A4 landscape; } .export-table{width:100%;table-layout:fixed;font-size:{{ '6.4pt' if wide else '7.8pt' }}} .export-table th,.export-table td{padding:{{ '4px 2px' if wide else '6px' }};overflow-wrap:break-word}{% if wide %} .export-table th{font-size:5.7pt}{% endif %} .export-table .badge{white-space:nowrap;{{ 'font-size:5.8pt;padding:1px 4px' if wide else '' }}} .informational{background:#eff6ff;color:#1d4ed8} .export-grid{grid-template-columns:repeat({{ data.summary|length if data.summary|length > 4 else 4 }},1fr)}</style>
{% if data.summary %}<div class="grid export-grid">{% for k in data.summary %}<div class="card"><div class="kpi-label">{{ k.label }}</div><div class="kpi-value">{{ k.value }}</div></div>{% endfor %}</div>{% endif %}
<h2>{{ data.heading }} <span class="small">{{ data.rows|length }} row{{ '' if data.rows|length == 1 else 's' }}</span></h2>
{% if data.rows %}<table class="export-table">{% if wide %}<colgroup><col style="width:9%"><col style="width:6.5%">{% for c in data.columns[2:-1] %}<col>{% endfor %}<col style="width:8.5%"></colgroup>{% endif %}<tr>{% for c in data.columns %}<th>{{ c }}</th>{% endfor %}</tr>{% for r in data.rows %}<tr>{% for v in r %}{% set key = (v|string)|lower|replace(' ', '_') %}<td>{% if key in data.badges %}<span class="badge {{ key }}">{{ data.badges[key] }}</span>{% else %}{{ v if v is not none else '' }}{% endif %}</td>{% endfor %}</tr>{% endfor %}</table>{% else %}<p class="muted">There is no data for the current filters.</p>{% endif %}
{% endblock %}"""

_TEMPLATES = {"builder": BUILDER, "performance": PERFORMANCE, "table": TABLE, "base": BASE, "executive": EXECUTIVE, "compliance": COMPLIANCE, "capacity": CAPACITY, "incident": INCIDENT, "custom": CUSTOM}
# autoescape: hostnames, findings and messages come from uploaded diagnostic
# files; without escaping they could inject markup into the PDF.
def _symbol_uri() -> str:
    """Default symbol as a data URI. The PDF renderer fetches nothing remote."""
    import base64
    from pathlib import Path

    for base in (*Path(__file__).resolve().parents, Path.cwd()):
        svg = base / "services" / "shared" / "brand" / "symbol.svg"
        if svg.is_file():
            return "data:image/svg+xml;base64," + base64.b64encode(svg.read_bytes()).decode()
    return ""


def _grade_label(value: object, empty: str = "Not assessed") -> str:
    return health_grade_label(value, empty=empty)


def _alert_label(value: object) -> str:
    text = str(value or "").strip().lower()
    if text == "warning":
        return "Moderate"
    if text == "informational":
        return "Informational"
    if text == "critical":
        return "Critical"
    return health_grade_label(value)


_jinja_env = Environment(loader=DictLoader(_TEMPLATES), autoescape=True)
_jinja_env.filters["grade_label"] = _grade_label
_jinja_env.filters["alert_label"] = _alert_label
# The custom template embeds the data set with |tojson; ids and timestamps are
# UUID/datetime objects, which the default encoder rejects (custom reports
# always failed). Encode anything unknown as a string.
_jinja_env.globals["brand_logo"] = _symbol_uri()
_jinja_env.globals["cover_logo"] = _symbol_uri()
_jinja_env.globals["symbol_logo"] = _symbol_uri()
_jinja_env.globals["custom_logo"] = False
_jinja_env.globals["brand_css"] = ""
_jinja_env.policies["json.dumps_kwargs"] = {"default": str, "sort_keys": True}

# CATEGORY_LABELS is the shared catalogue (imported above). Alias keys such as
# ``cpu`` are folded onto those 16 names before a report counts coverage.


def _date(value: Any) -> str:
    if not value: return " - "
    if isinstance(value, datetime): return value.astimezone(timezone.utc).strftime("%d %b %Y %H:%M UTC")
    try: return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%d %b %Y %H:%M")
    except Exception: return str(value)


def _enum_value(value: Any) -> str:
    if value is None: return "unknown"
    return getattr(value, "value", str(value)).lower()


async def generate_pdf(report_id: uuid.UUID, session: AsyncSession) -> bool:
    result = await session.execute(select(Report).options(selectinload(Report.template)).where(Report.id == report_id))
    report: Optional[Report] = result.scalar_one_or_none()
    if report is None: logger.error("Report %s not found", report_id); return False
    report.status = ReportStatus.generating; report.generated_at = datetime.now(timezone.utc); await session.flush()
    try:
        params = report.parameters or {}
        data = await gather_data(report.template.name, report.client_id, params.get("date_range", {}), session, asset_ids=params.get("asset_ids"))
        data["branding"] = await _client_branding(report.client_id, session)
        requester = None
        if report.generated_by:
            # Savepoint: a failed lookup must not abort the report's transaction.
            try:
                async with session.begin_nested():
                    requester = (await session.execute(text("SELECT COALESCE(NULLIF(TRIM(full_name), ''), email) FROM users WHERE id=:id"), {"id": report.generated_by})).scalar_one_or_none()
            except Exception:
                logger.warning("Could not resolve report requester %s", report.generated_by)
                requester = None
        data["requested_by"] = requester or "Baseline"
        html = render_html(report.template.name, data, report)
        pdf = html_to_pdf(html)
        report.minio_path = upload_to_minio(pdf, report_id); report.file_size = len(pdf); report.status = ReportStatus.completed; report.completed_at = datetime.now(timezone.utc)
        await session.flush()
        if report.schedule_id:
            from app.services.delivery import deliver_report
            await deliver_report(report, pdf, data, session)
            await session.flush()
        logger.info("Report %s generated with %d bytes and %d assets", report_id, len(pdf), data.get("total_assets",0)); return True
    except Exception as exc:
        logger.exception("Report %s generation failed: %s", report_id, exc); report.status = ReportStatus.failed; report.error_message = str(exc); report.completed_at = datetime.now(timezone.utc); await session.flush(); return False


async def _client_branding(client_id, session: AsyncSession) -> dict:
    try:
        raw = (await session.execute(
            text("SELECT value FROM system_settings WHERE key=:key"),
            {"key": branding_key(str(client_id))},
        )).scalar_one_or_none()
        if isinstance(raw, str):
            import json
            raw = json.loads(raw)
        if not isinstance(raw, dict):
            raw = None
    except Exception:
        raw = None
    branding = normalise_branding(raw, str(client_id))
    try:
        import json as _json
        from services.shared.organisation import normalise_workspace
        ws = (await session.execute(text("SELECT value FROM system_settings WHERE key = 'workspace'"))).scalar_one_or_none()
        if isinstance(ws, str):
            ws = _json.loads(ws)
        if isinstance(ws, dict):
            org = normalise_workspace(ws)
            branding["product_name"] = org["product_name"]
            branding["footer"] = org["email_footer"]
            if branding.get("using_default"):
                branding["primary_color"] = org["primary_color"]
                branding["accent_color"] = org["accent_color"]
                branding["logo_data_uri"] = org["logo_light_data_uri"] or branding.get("logo_data_uri")
    except Exception:
        pass
    return branding


async def gather_data(template_type: ReportTemplateType, client_id: uuid.UUID, date_range: Dict[str, Any], session: AsyncSession, asset_ids: Optional[list] = None) -> Dict[str, Any]:
    start = date_range.get("start") or (datetime.now(timezone.utc)-timedelta(days=30)).date().isoformat()
    end = date_range.get("end") or datetime.now(timezone.utc).date().isoformat()
    start_dt = datetime.fromisoformat(str(start).replace("Z", "+00:00")); end_dt = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
    if start_dt.tzinfo is None: start_dt=start_dt.replace(tzinfo=timezone.utc)
    if end_dt.tzinfo is None: end_dt=end_dt.replace(tzinfo=timezone.utc)
    if len(str(end)) <= 10: end_dt += timedelta(days=1)

    client_name = str(client_id)
    try:
        client_name = (await session.execute(text("SELECT name FROM clients WHERE id=:id"), {"id":client_id})).scalar_one_or_none() or client_name
    except Exception: pass

    assets_res = await session.execute(text("""
        SELECT id, hostname, machine_id, os_version, system_type::text AS system_type, cpu_cores, memory_gb, disk_gb, health_score, status::text AS status
        FROM assets WHERE tenant_id=:client_id ORDER BY hostname
    """), {"client_id":client_id})
    asset_rows = [dict(r._mapping) for r in assets_res]
    if asset_ids:
        wanted = {str(item) for item in asset_ids if item}
        asset_rows = [row for row in asset_rows if str(row["id"]) in wanted]

    analyses_res = await session.execute(text("""
        SELECT DISTINCT ON (asset_id) asset_id, overall_health_score, overall_status, parsed_metrics, health_checks, completed_at
        FROM output_file_analyses
        WHERE tenant_id=:client_id AND status='completed'
        ORDER BY asset_id, COALESCE(parsed_metrics->>'date', '') DESC, completed_at DESC
    """), {"client_id":client_id})
    analyses = {str(r._mapping["asset_id"]):dict(r._mapping) for r in analyses_res}

    def blank_counts():
        return {"critical": 0, "moderate": 0, "low": 0, "pass": 0, "not_assessed": 0, "assessed": 0}

    def bump(bucket: dict, status, rulebook_grade=None) -> None:
        grade = health_grade_from(status, rulebook_grade)
        if grade not in ("critical", "moderate", "low", "pass"):
            grade = "not_assessed"
        bucket[grade] += 1
        if grade != "not_assessed":
            bucket["assessed"] += 1

    assets=[]; category_counts={k: blank_counts() for k in (*CATEGORY_LABELS, "other")}; all_findings=[]
    for a in asset_rows:
        aid=str(a["id"]); an=analyses.get(aid); parsed=(an or {}).get("parsed_metrics") or {}; cats=parsed.get("categories") or {}
        if not cats:
            for g in parsed.get("groups",[]) or []:
                cats[g.get("group_name","")]={"status":g.get("severity","not_assessed"),"coverage":"partial" if g.get("metrics") or g.get("raw_data") else "none","findings":[]}
        cats = canonical_categories(cats)
        for key in CATEGORY_LABELS:
            c=cats.get(key) or {}
            bump(category_counts[key], c.get("status"), c.get("rulebook_grade") or c.get("grade"))
        for key, raw in cats.items():
            if key in CATEGORY_LABELS or not isinstance(raw, dict):
                continue
            bump(category_counts["other"], raw.get("status"), raw.get("rulebook_grade") or raw.get("grade"))
        for f in (an or {}).get("health_checks") or []:
            details = f.get("details") if isinstance(f.get("details"), dict) else {}
            sev = health_grade_from(f.get("severity") or f.get("status"), details.get("grade"))
            if sev not in ("critical", "moderate", "low"):
                continue
            raw_category = f.get("category") or details.get("category", "")
            all_findings.append({"asset":a["hostname"],"severity":sev,"message":f.get("message") or f.get("check_name") or "Finding","category":category_label(raw_category) if raw_category else ""})
        score=(an or {}).get("overall_health_score")
        raw_status=(an or {}).get("overall_status")
        host_grade = (parsed.get("assessment") or {}).get("host_grade") if isinstance(parsed.get("assessment"), dict) else None
        if raw_status or host_grade:
            status = health_grade_from(raw_status, host_grade)
        elif score is not None:
            status = health_grade(severity_for_score(float(score)))
        else:
            status="not_assessed"

        def metric_value(category_key: str, names: tuple[str, ...]):
            metrics = ((cats.get(category_key) or {}).get("metrics") or {}) if isinstance(cats, dict) else {}
            for metric_name in names:
                metric = metrics.get(metric_name)
                if isinstance(metric, dict) and metric.get("value") is not None:
                    return metric.get("value"), str(metric.get("unit") or "")
            return None, ""

        cpu_value, _ = metric_value("cpu_processor", ("logical_cpu_count", "cpu_count"))
        memory_value, memory_unit = metric_value("memory", ("configured_memory_mb", "total_memory_mb", "total_memory"))
        storage_value, storage_unit = metric_value("disk_storage_performance", ("total_storage_gb", "total_size_gb", "storage_capacity_gb", "total_disk_gb"))
        memory_gb = a.get("memory_gb")
        if isinstance(memory_value, (int, float)):
            memory_gb = round(float(memory_value) / 1024, 1) if memory_unit.lower() == "mb" else float(memory_value)
        storage_gb = a.get("disk_gb")
        if isinstance(storage_value, (int, float)):
            storage_gb = float(storage_value) / 1024 if storage_unit.lower() == "mb" else float(storage_value)

        assets.append({**a,"id":aid,"machine_id":a.get("machine_id"),"score":score,"status":status,"os_type":parsed.get("os_type"),"generated_at":_date(parsed.get("date") or (an or {}).get("completed_at")),"categories":cats,"cpu_cores":cpu_value if isinstance(cpu_value,(int,float)) else a.get("cpu_cores"),"memory_gb":memory_gb,"disk_gb":storage_gb})

    alerts_res = await session.execute(text("""
        SELECT al.id, al.asset_id, al.severity::text AS severity, al.status::text AS status, al.title, al.description,
               al.category_key, al.metric_key, al.metric_value, al.metric_unit, al.threshold_warning, al.threshold_critical,
               al.source_filename, al.created_at, al.resolved_at, a.hostname, a.machine_id
        FROM alerts al LEFT JOIN assets a ON a.id=al.asset_id
        WHERE al.client_id=:client_id AND al.created_at >= :start AND al.created_at < :end
        ORDER BY al.created_at DESC
    """), {"client_id":client_id,"start":start_dt,"end":end_dt})
    alerts=[]
    for r in alerts_res:
        d=dict(r._mapping); d["severity"]=_enum_value(d["severity"]); d["status"]=_enum_value(d["status"]); d["created_at"]=_date(d["created_at"]); d["resolved_at"]=_date(d["resolved_at"]) if d["resolved_at"] else None; alerts.append(d)

    analysed=[a for a in assets if a["score"] is not None]
    estate = summarise_scores([a["score"] for a in analysed])
    health_score = round(estate["worst_score"]) if estate["worst_score"] is not None else 0
    average_health_score = estate["average_score"]
    statuses=[str(a.get("status") or "not_assessed").lower() for a in analysed]
    grade_rank = {"critical": 0, "moderate": 1, "low": 2, "pass": 3}
    ranked = [s for s in statuses if s in grade_rank]
    effective_status = min(ranked, key=lambda s: grade_rank[s]) if ranked else "not_assessed"
    category_summary=[]
    for key,label in (*CATEGORY_LABELS.items(), ("other", "Other")):
        c=category_counts[key]
        if key == "other" and not c["assessed"]:
            continue
        passing = c["pass"] + c["low"]
        category_summary.append({
            "key": key, "label": label, **c,
            "healthy": passing, "warning": c["moderate"],
            "healthy_percent": round(passing * 100 / c["assessed"]) if c["assessed"] else 0,
        })
    severity_rank={"critical":0,"moderate":1,"low":2,"pass":3,"warning":1,"healthy":3}; all_findings.sort(key=lambda f:severity_rank.get(f["severity"],9))
    inactive_alert={"resolved","superseded"}
    open_alerts=sum(1 for a in alerts if a["status"] not in inactive_alert); critical_alerts=sum(1 for a in alerts if a["severity"]=="critical" and a["status"] not in inactive_alert)
    alert_breakdown={k:0 for k in ("critical","warning","informational","open","acknowledged","escalated","resolved","superseded")}
    for alert in alerts:
        if alert.get("severity") in alert_breakdown: alert_breakdown[alert["severity"]]+=1
        if alert.get("status") in alert_breakdown: alert_breakdown[alert["status"]]+=1
    executive_narrative = ""
    recommendations=[]
    if critical_alerts: recommendations.append(f"Prioritise the {critical_alerts} critical alert(s) recorded in the reporting period and confirm remediation ownership.")
    crit_cats=[c["label"] for c in category_summary if c["critical"]>0]
    if crit_cats: recommendations.append("Review critical category health in: " + ", ".join(crit_cats[:6]) + ("." if len(crit_cats)<=6 else ", and others."))
    low_coverage=[c["label"] for c in category_summary if analysed and c["assessed"] < len(analysed)*0.5]
    if low_coverage: recommendations.append("Improve diagnostic coverage for categories with limited collection: " + ", ".join(low_coverage[:5]) + ".")
    if not recommendations: recommendations.append("No estate-wide critical condition is evident from the selected data. Continue routine monitoring and review moderate findings.")

    compliance_findings=[f for f in all_findings if f.get("category")=="configuration_tuning_compliance"]
    security_findings=[f for f in all_findings if f.get("category")=="licensing_security"]
    def cat_rows(key):
        out=[]
        for a in assets:
            c=a["categories"].get(key,{}) if isinstance(a["categories"],dict) else {}; out.append({"hostname":a["hostname"],"status":health_grade_from(c.get("status"), c.get("rulebook_grade") or c.get("grade")) if isinstance(c, dict) else "not_assessed","coverage":c.get("coverage","none") if isinstance(c, dict) else "none","findings":len((c.get("findings") or []) if isinstance(c, dict) else [])})
        return out
    capacity_keys={"memory","paging_swap","filesystem","disk_storage_performance"}
    capacity_findings=[f for f in all_findings if f.get("category") in capacity_keys]

    asset_issues=[]
    passing_checks=[]
    findings_by_grade={"critical": [], "moderate": [], "low": []}
    for asset in assets:
        for key, cat in (asset.get("categories") or {}).items():
            if not isinstance(cat, dict):
                continue
            metrics = cat.get("metrics") if isinstance(cat.get("metrics"), dict) else {}
            for name, metric in metrics.items():
                if not isinstance(metric, dict):
                    continue
                sev = health_grade_from(metric.get("severity"), metric.get("grade"))
                shown = metric_label(name)
                row = {
                    "asset": asset["hostname"], "machine_id": asset.get("machine_id"),
                    "category": category_label(key), "metric": shown, "metric_key": name,
                    "value": metric.get("value"), "unit": metric.get("unit") or "",
                    "severity": sev, "warning": metric.get("threshold_warning"), "critical": metric.get("threshold_critical"),
                    "why": why_for(name), "fix": fix_for(name), "fix_text": fix_parts(name)[0], "fix_cmd": fix_parts(name)[1], "confirm": check_for(name),
                }
                threshold = metric.get("threshold_critical") if sev == "critical" else metric.get("threshold_warning")
                row["threshold"] = threshold if threshold is not None else "-"
                if sev == "pass":
                    passing_checks.append(row)
                    continue
                if sev not in findings_by_grade:
                    continue
                asset_issues.append(row)
                findings_by_grade[sev].append(row)
    executive_narrative = _audit_narrative(client_name, assets, findings_by_grade, open_alerts)
    grade_distribution = []
    for key, label in (("critical", "Critical"), ("moderate", "Moderate"), ("low", "Low"), ("pass", "Pass")):
        count = sum(1 for asset in assets if str(asset.get("status") or "") == key)
        grade_distribution.append({"key": key, "label": label, "count": count})
    grade_total = sum(item["count"] for item in grade_distribution) or 1
    for item in grade_distribution:
        item["percent"] = round(item["count"] * 100 / grade_total)
    return {"client_id":str(client_id),"client_name":client_name,"period":{"start":str(start),"end":str(end)},"assets":assets,"total_assets":len(assets),"analysed_assets":len(analysed),"health_score":health_score,"average_health_score":average_health_score,"effective_status":effective_status,"asset_issues":asset_issues,"findings_by_grade":findings_by_grade,"passing_checks":passing_checks,"grade_distribution":grade_distribution,"critical_findings":len(findings_by_grade["critical"]),"executive_narrative":executive_narrative,"alert_breakdown":alert_breakdown,"coverage_percent":round(len(analysed)*100/len(assets)) if assets else 0,"category_summary":category_summary,"top_findings":all_findings,"recommendations":recommendations,"alerts":alerts,"total_alerts":len(alerts),"open_alerts":open_alerts,"resolved_alerts":sum(1 for a in alerts if a["status"]=="resolved"),"critical_alerts":critical_alerts,"compliance_findings":compliance_findings,"security_findings":security_findings,"compliance_critical":sum(1 for f in compliance_findings if f["severity"]=="critical"),"compliance_rows":cat_rows("configuration_tuning_compliance"),"security_rows":cat_rows("licensing_security"),"capacity_findings":capacity_findings,"capacity_warnings":sum(1 for f in capacity_findings if f["severity"] in ("warning", "moderate")),"capacity_critical":sum(1 for f in capacity_findings if f["severity"]=="critical")}


def _audit_narrative(client_name: str, assets: list, findings_by_grade: dict, open_alerts: int) -> str:
    """Three to five sentences that name the worst systems and the top risks."""
    scored = [asset for asset in assets if asset.get("score") is not None]
    scored.sort(key=lambda asset: (asset["score"], asset.get("hostname") or ""))
    if not scored:
        return f"{client_name} has {len(assets)} systems and none has a completed analysis in this period."
    worst = scored[0]
    own = [item for item in findings_by_grade.get("critical", []) if item["asset"] == worst["hostname"]]
    if own:
        lead = own[0]
        unit = f" {lead['unit']}" if lead.get("unit") else ""
        first = f"{worst['hostname']} is the worst system in {client_name}, score {worst['score']}, grade {health_grade_label(worst['status'])}, because {lead['metric']} is {lead['value']}{unit}."
    else:
        first = f"{worst['hostname']} is the worst system in {client_name}, score {worst['score']}, grade {health_grade_label(worst['status'])}."
    sentences = [first]
    if len(scored) > 1:
        nxt = scored[1]
        sentences.append(f"{nxt['hostname']} is next at {nxt['score']}, grade {health_grade_label(nxt['status'])}.")
    passed = sum(1 for asset in scored if str(asset.get("status") or "") == "pass")
    crit_n = len(findings_by_grade.get("critical", []))
    mod_n = len(findings_by_grade.get("moderate", []))
    sentences.append(f"{passed} of {len(scored)} analysed systems are grade Pass. {crit_n} critical and {mod_n} moderate findings are in this report.")
    if open_alerts:
        sentences.append(f"{open_alerts} alerts are still open.")
    named = findings_by_grade.get("critical", [])[:2]
    if len(named) > 1:
        detail = " and ".join(f"{item['metric']} on {item['asset']}" for item in named)
        sentences.append(f"The critical checks are {detail}.")
    return " ".join(sentences[:5])


def _brand_render(data: Dict[str, Any] | None = None) -> Dict[str, Any]:
    branding = (data or {}).get("branding") or {}
    custom = branding.get("logo_data_uri") or ""
    symbol = "" if custom else _symbol_uri()
    # cover_logo stays set so the dark hero bar does not repeat the mark.
    # A custom upload replaces the default lockup. The default is the symbol
    # plus the word Baseline, drawn by the template in Plus Jakarta Sans.
    cover = custom or symbol
    return {
        "brand_logo": cover,
        "cover_logo": cover,
        "symbol_logo": symbol,
        "custom_logo": bool(custom),
        "brand_css": brand_css(branding),
        "product_name": branding.get("product_name") or "Baseline",
    }


def render_html(template_type: ReportTemplateType, data: Dict[str, Any], report: Report) -> str:
    if report.parameters.get("blocks"):
        from app.services import builder

        blocks = builder.resolve(builder.validate_blocks(report.parameters["blocks"]), data)
        dr = report.parameters.get("date_range") or {"start": (datetime.now(timezone.utc)-timedelta(days=30)).date().isoformat(), "end": datetime.now(timezone.utc).date().isoformat()}
        return _jinja_env.get_template("builder").render(**_brand_render(data),
            title=str(report.parameters.get("title") or "Custom Report")[:120],
            subtitle=str(report.parameters.get("description") or "Report designed in the Baseline report builder.")[:300],
            client_name=data.get("client_name", str(report.client_id)), generated_at=_date(report.generated_at),
            requested_by=data.get("requested_by", "Baseline"), date_range=dr, blocks=blocks, data=data)
    name=template_type.value if template_type.value in _TEMPLATES else "custom"; tmpl=_jinja_env.get_template(name)
    dr=report.parameters.get("date_range",{}) or {"start":(datetime.now(timezone.utc)-timedelta(days=30)).date().isoformat(),"end":datetime.now(timezone.utc).date().isoformat()}
    subtitles={"executive":"Executive infrastructure health, risk and coverage summary.","compliance":"Configuration, tuning, compliance, licensing and security posture.","capacity":"Resource capacity, pressure indicators and planning risks.","incident":"Alert and incident activity across the selected estate.","custom":"Custom infrastructure health report."}
    titles={"executive":"Health audit","compliance":"Compliance audit","capacity":"Capacity","incident":"Alerts","custom":"Health audit"}
    return tmpl.render(**_brand_render(data), title=titles.get(name,"Custom Report"),subtitle=subtitles.get(name,subtitles["custom"]),client_name=data.get("client_name",str(report.client_id)),generated_at=_date(report.generated_at),requested_by=data.get("requested_by","Baseline"),date_range=dr,data=data)


def _no_remote_fetch(url: str, *args, **kwargs):
    """Policy check used by the fetcher: only inline data: URIs. Reports
    never need remote resources, and fetching them would allow SSRF from
    report data."""
    if not url.startswith("data:"):
        raise ValueError("remote resources are disabled in reports")
    return url


def _offline_fetcher():
    from weasyprint.urls import URLFetcher

    class OfflineFetcher(URLFetcher):
        def fetch(self, url, headers=None):
            _no_remote_fetch(url)
            return super().fetch(url, headers)

    return OfflineFetcher(allowed_protocols=("data",))


def html_to_pdf(html_content: str) -> bytes:
    return HTML(string=html_content, url_fetcher=_offline_fetcher()).write_pdf()


def upload_to_minio(pdf_bytes: bytes, report_id: uuid.UUID) -> str:
    from minio import Minio
    client=Minio(settings.minio_endpoint,access_key=settings.minio_access_key,secret_key=settings.minio_secret_key,secure=False); bucket=settings.minio_reports_bucket
    if not client.bucket_exists(bucket): client.make_bucket(bucket)
    name=f"{report_id}.pdf"; client.put_object(bucket,name,io.BytesIO(pdf_bytes),len(pdf_bytes),content_type="application/pdf"); return f"{bucket}/{name}"


# ---------------------------------------------------------------------------
# Asset Performance tab PDF (client UAT-089): the selected metric categories,
# current evaluation and recommendations of one asset's latest analysis.
# ---------------------------------------------------------------------------

def _plain(value: Any) -> Any:
    if value is None: return None
    if isinstance(value, float): return round(value, 2)
    if isinstance(value, (int, str)): return value
    import json
    return json.dumps(value, default=str)


def _headline(score: Any, status: Any, severities: list, *, preserve_score: bool = False, gates: dict | None = None) -> Dict[str, Any]:
    """Show the stored score. Grade it from the health score gates when present.

    Rulebook captures keep their collected-only percentage and stored grade.
    A metric grade does not pull the number down to ``threshold - 1``.
    """
    del severities
    if score is None:
        text = str(status or "").strip().lower()
        if text == "low":
            return {"score": None, "severity": "low"}
        return {"score": None, "severity": canonical_severity(status) if status else "not_assessed"}
    value = int(round(float(score)))
    if preserve_score or not gates:
        text = str(status or "").strip().lower()
        if text == "low":
            return {"score": value, "severity": "low"}
        return {"score": value, "severity": canonical_severity(status) if status else "not_assessed"}
    from services.shared.health_scoring import DEFAULT_LOW_BELOW, severity_for_score
    graded = severity_for_score(
        value,
        float(gates.get("warning_below", 70)),
        float(gates.get("critical_below", 40)),
        float(gates.get("low_below", DEFAULT_LOW_BELOW)),
    )
    return {"score": value, "severity": graded}


def _severities(parsed: Dict[str, Any]) -> list:
    out = []
    for c in (parsed.get("categories") or {}).values():
        if not isinstance(c, dict): continue
        if c.get("status"): out.append(c["status"])
        metrics = c.get("metrics")
        if isinstance(metrics, dict):
            out.extend(m.get("severity") for m in metrics.values() if isinstance(m, dict) and m.get("severity"))
    return out


async def gather_performance(asset: Dict[str, Any], categories: list, upload_id: Optional[uuid.UUID], session: AsyncSession) -> Optional[Dict[str, Any]]:
    """Latest completed analysis of the asset (or the given upload's), in the
    same order the Performance tab uses: the output file's generated time."""
    rows = (await session.execute(text("""
        SELECT upload_id, overall_health_score, overall_status, parsed_metrics, health_checks, completed_at
        FROM output_file_analyses
        WHERE asset_id=:asset_id AND status='completed'
        ORDER BY COALESCE(parsed_metrics->>'date', '') DESC, completed_at DESC
        LIMIT 50
    """), {"asset_id": asset["id"]})).mappings().all()
    if not rows: return None
    latest = rows[0]
    if upload_id is not None:
        latest = next((r for r in rows if str(r["upload_id"]) == str(upload_id)), None)
        if latest is None: return None
    parsed = latest["parsed_metrics"] or {}
    cats = canonical_categories(parsed.get("categories") or {})
    evidence = [item for item in (latest["health_checks"] or []) if isinstance(item, dict)]
    for category in cats.values():
        if isinstance(category, dict):
            evidence.extend(item for item in (category.get("findings") or []) if isinstance(item, dict))
    available = [k for k in CATEGORY_LABELS if isinstance(cats.get(k), dict)]
    selected = [k for k in CATEGORY_LABELS if k in categories and k in available]
    out_categories, issues = [], []
    for key in selected:
        c = cats[key]; label = CATEGORY_LABELS[key]; metrics = []
        raw_metrics = c.get("metrics") if isinstance(c.get("metrics"), dict) else {}
        for name, raw in raw_metrics.items():
            m = raw if isinstance(raw, dict) else {"value": raw}
            sev = resolve_metric_severity(m, evidence, key, str(name))
            if sev == "informational":
                sev = "info"
            elif sev not in ("healthy", "warning", "critical", "low", "pass"):
                sev = "not_assessed"
            row = {"label": str(name).replace("_", " ").title(), "name": str(name).replace("_", " "), "metric_key": str(name), "value": _plain(m.get("value")),
                   "unit": str(m.get("unit") or ""), "severity": sev, "score": _plain(m.get("score")),
                   "warning": _plain(m.get("threshold_warning")), "critical": _plain(m.get("threshold_critical")),
                   "recommendation": m.get("recommendation") or m.get("remediation") or ""}
            metrics.append(row)
            if sev in ("warning", "critical", "low"):
                issues.append({**row, "category": label, "severity": sev})
        status = health_grade_from(c.get("status"), c.get("rulebook_grade") or c.get("grade"))
        out_categories.append({"key": key, "label": label, "status": status, "metrics": metrics})
    history = []
    for r in reversed(rows):
        p = r["parsed_metrics"] or {}
        row_gates = p.get("overall_score_evaluation") if isinstance(p.get("overall_score_evaluation"), dict) else None
        history.append({"generated_at": _date(p.get("date") or r["completed_at"]), **_headline(r["overall_health_score"], r["overall_status"], _severities(p), preserve_score=bool((p.get("assessment") or {}).get("score_model")), gates=None if (p.get("assessment") or {}).get("score_model") else row_gates)})
    gates = parsed.get("overall_score_evaluation") if isinstance(parsed.get("overall_score_evaluation"), dict) else None
    recommendations = []
    for issue in issues:
        advice = remediation_for(issue.get("metric_key"), issue.get("recommendation"))
        detail = f"{issue['name']} is {issue['value']}"
        if issue.get("unit"):
            detail += f" {issue['unit']}"
        detail += f" ({health_grade_label(issue['severity'])})."
        recommendations.append({
            "category": issue["category"], "severity": issue["severity"],
            "text": f"{detail} {advice}".strip() if advice else detail,
        })
    finding_messages = []
    for check in latest["health_checks"] or []:
        if not isinstance(check, dict):
            continue
        details = check.get("details") if isinstance(check.get("details"), dict) else {}
        grade = str(details.get("grade") or "").strip().lower()
        sev = grade if grade in ("critical", "moderate", "low") else canonical_severity(check.get("severity") or check.get("status"))
        if sev not in ("warning", "critical", "moderate", "low"):
            continue
        finding_messages.append({
            "severity": sev,
            "category": category_label(details.get("category") or check.get("category")),
            "message": check.get("message") or check.get("check_name") or "Finding",
        })
    preserve = bool((parsed.get("assessment") or {}).get("score_model"))
    headline = _headline(latest["overall_health_score"], latest["overall_status"], [] if preserve else _severities(parsed), preserve_score=preserve, gates=None if preserve else gates)
    host_grade = (parsed.get("assessment") or {}).get("host_grade")
    if host_grade:
        headline["rulebook_grade"] = host_grade
    return {"hostname": asset["hostname"], "machine_id": asset.get("machine_id") or "", "os_version": asset.get("os_version"), "client_name": asset.get("client_name") or "",
            "upload_id": str(latest["upload_id"]), "generated_at": _date(parsed.get("date") or latest["completed_at"]),
            "headline": headline,
            "gates": {
                "warning_below": gates.get("warning_below"),
                "critical_below": gates.get("critical_below"),
                **({"low_below": gates["low_below"]} if "low_below" in gates else {}),
            } if gates else None,
            "available_count": len(available), "categories": out_categories, "issues": issues,
            "recommendations": recommendations, "finding_messages": finding_messages, "history": history[-20:],
            "branding": asset.get("branding") or {}}


def render_performance_html(data: Dict[str, Any], requested_by: str) -> str:
    return _jinja_env.get_template("performance").render(**_brand_render(data),
        title="Performance Report", subtitle=f"{data['hostname']}: selected performance metrics, current evaluation and recommendations.",
        client_name=data.get("client_name") or "-", generated_at=_date(datetime.now(timezone.utc)), requested_by=requested_by,
        date_range={}, period_label="Output file generated", period_text=data["generated_at"],
        footer_note="Data reflects the latest analysed output file for this asset and the categories selected on the Performance tab.",
        data=data)


# ---------------------------------------------------------------------------
# Page exports as PDF: Health Analytics, Alerts and Audit Logs. The page sends
# the rows it already shows (and exports as CSV), so the PDF always matches
# the CSV and the page's filters exactly.
# ---------------------------------------------------------------------------

TABLE_EXPORTS = {
    "analytics": ("Health Analytics", "Cross-client health across all system metric categories.", "Asset health"),
    "alerts": ("Alerts", "System alerts for the current tab and filters.", "Alerts"),
    "audit": ("Audit Logs", "Security-sensitive user and system activity.", "Audit events"),
}

# Status words rendered as coloured badges, with the label shown in the PDF.
_BADGES = {
    "healthy": "Pass", "ok": "Pass", "pass": "Pass", "passed": "Pass",
    "warning": "Moderate", "moderate": "Moderate", "low": "Low",
    "critical": "Critical", "not_assessed": "No data",
    "informational": "Informational", "open": "Open", "acknowledged": "Acknowledged", "escalated": "Escalated",
    "resolved": "Resolved", "superseded": "Superseded", "failed": "Failed",
}


def render_table_html(kind: str, columns: list, rows: list, summary: list, scope: str,
                      filters: str, requested_by: str) -> str:
    title, subtitle, heading = TABLE_EXPORTS[kind]
    badges = _BADGES if kind != "audit" else {}
    return _jinja_env.get_template("table").render(**_brand_render({}),
        title=title, subtitle=subtitle, client_name=scope or "-", generated_at=_date(datetime.now(timezone.utc)),
        requested_by=requested_by, date_range={}, period_label="Filters", period_text=filters or "No filters",
        footer_note="Data reflects the rows shown on the page with the filters applied when the export was made.",
        data={"heading": heading, "columns": columns, "rows": rows, "summary": summary, "badges": badges})
