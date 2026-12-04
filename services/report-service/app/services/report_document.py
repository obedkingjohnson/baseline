"""Audit-document HTML for Baseline reports.

The cover, summary and findings are set in Plus Jakarta Sans, embedded
below. Commands stay in a monospace face because they are commands, not labels.
"""
from __future__ import annotations

import base64
from pathlib import Path

from services.shared.health_catalog import remediation_for

_FONT_DIR = Path(__file__).resolve().parents[3] / "shared" / "brand" / "fonts"


def _face(filename: str, family: str, weight: int) -> str:
    path = _FONT_DIR / filename
    if not path.is_file():
        return ""
    encoded = base64.b64encode(path.read_bytes()).decode()
    return (
        f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:normal;"
        f"src:url(data:font/woff;base64,{encoded}) format('woff');}}"
    )


def font_css() -> str:
    return "".join((
        _face("plus-jakarta-sans-latin-400-normal.woff", "Plus Jakarta Sans", 400),
        _face("plus-jakarta-sans-latin-500-normal.woff", "Plus Jakarta Sans", 500),
        _face("plus-jakarta-sans-latin-600-normal.woff", "Plus Jakarta Sans", 600),
        _face("jetbrains-mono-latin-400-normal.woff", "JetBrains Mono", 400),
    ))


WHY = {
    "utilization_percent": "CPU this busy leaves no headroom for a batch window or a failover.",
    "wait_percent": "I/O wait at this level means work is stalled on storage, not short of CPU.",
    "load_average_1m": "The run queue is deeper than the LPAR can clear.",
    "memory_used_percent": "Memory this full starts paging and slows every workload on the LPAR.",
    "paging_space_used_percent": "Paging space this full can stall the LPAR on the next spike.",
    "page_outs": "Sustained page-outs mean the LPAR is already short of memory.",
    "capacity_percent": "A filesystem this full fails the next write that needs the space.",
    "max_disk_utilization_percent": "A disk this busy queues every read and write behind it.",
    "read_latency_ms": "Reads this slow show up as application timeouts.",
    "write_latency_ms": "Writes this slow hold commits and backups.",
    "missing_physical_volumes": "A missing physical volume puts the volume group at risk of a failed logical volume.",
    "failed_paths": "A failed path leaves the disk one fault away from going offline.",
    "missing_paths": "A missing path means the disk has no backup route.",
    "fc_errors": "Fibre-channel errors drop traffic to the storage array.",
    "error_percent": "Interface errors at this rate drop sessions.",
    "drop_percent": "Packet drops at this rate mean the interface is congested.",
    "failed_services": "A failed service is a workload that is not running.",
    "failed_nodes": "A failed cluster node cannot take over if the surviving node fails.",
    "entitlement_consumption_percent": "The LPAR is above its entitlement and will be capped when the frame is busy.",
    "boot_age_days": "This uptime is long enough that a reboot is the pending maintenance.",
    "failed_devices": "A failed device is already in the error log and will not recover on its own.",
    "failed_compliance_checks": "The system has drifted from the tuning the rulebook expects.",
    "security_findings": "These security findings are still open on the system.",
}

# Prose, then the command an AIX 7.2 or 7.3 admin would run.
# chps -s grows an existing paging space. mkps creates one.
# Entitled capacity is an HMC change. maxuproc is a process limit, not entitlement.
# en0 is the interface. ent0 is the adapter.
FIX = {
    "utilization_percent": ("Raise entitled capacity on the HMC", "chhwres -r proc -m <managed-system> -o a -p <lpar> --procunits 0.5"),
    "wait_percent": ("Move the busy logical volume off the hot disk", "migratepv -l lvdata hdisk0 hdisk1"),
    "load_average_1m": ("Stop the runaway process, or raise entitled capacity on the HMC", "chhwres -r proc -m <managed-system> -o a -p <lpar> --procunits 0.5"),
    "memory_used_percent": ("Add memory on the HMC", "chhwres -r mem -m <managed-system> -o a -p <lpar> -q 4096"),
    "paging_space_used_percent": ("Grow paging space hd6 by 8 LPs", "chps -s 8 hd6"),
    "page_outs": ("Add memory on the HMC", "chhwres -r mem -m <managed-system> -o a -p <lpar> -q 4096"),
    "capacity_percent": ("Grow /var", "chfs -a size=+2G /var"),
    "max_disk_utilization_percent": ("Move the busy logical volume to a quieter disk", "migratepv -l lvdata hdisk0 hdisk1"),
    "read_latency_ms": ("Move the hot logical volume off the busy disk", "migratepv -l lvdata hdisk1 hdisk3"),
    "write_latency_ms": ("Move the hot logical volume off the busy disk", "migratepv -l lvdata hdisk1 hdisk3"),
    "missing_physical_volumes": ("Rediscover the disk, then vary on the volume group", "cfgmgr"),
    "failed_paths": ("Enable the failed path", "chpath -l hdisk2 -p fscsi0 -s ena"),
    "missing_paths": ("Rediscover the missing path", "cfgmgr"),
    "fc_errors": ("Reconfigure the fibre adapter after the cable is reseated", "cfgmgr -l fcs0"),
    "error_percent": ("Bring the interface up after the cable is replaced", "chdev -l en0 -a state=up"),
    "drop_percent": ("Raise the adapter receive queue for the next boot", "chdev -l ent0 -a rx_que_sz=8192 -P"),
    "failed_services": ("Restart the failed service", "startsrc -s inetd"),
    "failed_nodes": ("Start cluster services on the node", "clstart -m <node>"),
    "entitlement_consumption_percent": ("Raise entitled capacity on the HMC", "chhwres -r proc -m <managed-system> -o a -p <lpar> --procunits 0.5"),
    "boot_age_days": ("Reboot at the next window", "shutdown -Fr"),
    "failed_devices": ("Reconfigure the failed device", "cfgmgr"),
    "failed_compliance_checks": ("Set the drifted tunable back to the rulebook value", "no -p -o <tunable>=<value>"),
    "security_findings": ("Close remote root login", "chuser rlogin=false root"),
}

CHECK = {
    "utilization_percent": "lparstat -i",
    "wait_percent": "vmstat 1 5",
    "load_average_1m": "uptime",
    "memory_used_percent": "svmon -G",
    "paging_space_used_percent": "lsps -a",
    "page_outs": "vmstat 1 5",
    "capacity_percent": "df -g",
    "max_disk_utilization_percent": "iostat -D 1 2",
    "read_latency_ms": "iostat -D 1 2",
    "write_latency_ms": "iostat -D 1 2",
    "missing_physical_volumes": "lspv",
    "failed_paths": "lspath",
    "missing_paths": "lspath",
    "fc_errors": "fcstat fcs0",
    "error_percent": "entstat -d ent0",
    "drop_percent": "entstat -d ent0",
    "failed_services": "lssrc -a",
    "failed_nodes": "clRGinfo",
    "entitlement_consumption_percent": "lparstat -i",
    "boot_age_days": "uptime",
    "failed_devices": "errpt",
    "failed_compliance_checks": "errpt -d H",
    "security_findings": "lsuser -a rlogin root",
}


def metric_label(metric_key: str) -> str:
    key = str(metric_key or "")
    from services.shared.health_catalog import CATEGORIES
    for category in CATEGORIES:
        for metric in category["metrics"]:
            if metric["key"] == key:
                return str(metric["label"])
    text = key.replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else "Check"


def why_for(metric_key: str) -> str:
    key = str(metric_key or "")
    if key in WHY:
        return WHY[key]
    text = remediation_for(key)
    return text or "The recorded value is past the threshold for this grade."


def fix_parts(metric_key: str) -> tuple[str, str]:
    item = FIX.get(str(metric_key or ""))
    if not item:
        return "", ""
    return item


def fix_for(metric_key: str) -> str:
    text, command = fix_parts(metric_key)
    if text and command:
        return f"{text}: {command}"
    return text or command


def check_for(metric_key: str) -> str:
    return CHECK.get(str(metric_key or ""), "")


BASE = r"""
<!DOCTYPE html><html><head><meta charset="utf-8"><title>{{ title }}</title>
<style>
""" + font_css() + r"""
@page { size: A4; margin: 16mm 16mm 18mm;
  @bottom-left { content: "{{ product_name }}"; color: #57534E; font-family: "Plus Jakarta Sans", sans-serif; font-size: 8pt; }
  @bottom-right { content: counter(page) " / " counter(pages); color: #57534E; font-family: "Plus Jakarta Sans", sans-serif; font-size: 8pt; }
}
* { box-sizing: border-box; }
body { font-family: "Plus Jakarta Sans", sans-serif; color: #171717; font-size: 9.5pt; line-height: 1.45; margin: 0; }
.hero { background: #171717; color: #FFFFFF; padding: 10px 14px; border-bottom: 3px solid #171717; }
.hero h1 { font-family: "Plus Jakarta Sans", sans-serif; font-size: 11pt; font-weight: 400; color: #FFFFFF; margin: 4px 0 0; }
.hero .brand { font-size: 9pt; }
.hero .logo { height: 22px; width: auto; display: block; }
.cover { padding-top: 8mm; }
.cover h1 { font-family: "Plus Jakarta Sans", sans-serif; font-weight: 400; font-size: 28pt; line-height: 1.15; letter-spacing: -0.03em; margin: 0 0 8mm; }
.cover-meta { margin: 0 0 10mm; }
.cover-meta td { width: 50%; }
.fix-cmd { display: block; margin-top: 4px; }
.cover .client { font-size: 14pt; margin: 0 0 4px; }
.cover .when { color: #44403C; margin: 0 0 18px; }
.grade-lockup { margin: 10mm 0; }
.grade-letter { font-family: "Plus Jakarta Sans", sans-serif; font-weight: 500; font-size: 28pt; line-height: 1; letter-spacing: -0.03em; }
.grade-score { font-family: "Plus Jakarta Sans", sans-serif; font-weight: 500; font-size: 28pt; padding-left: 16px; font-variant-numeric: tabular-nums; }
.grade-note { color: #44403C; font-size: 10pt; padding-left: 16px; }
.band { width: 100%; border-collapse: collapse; margin-top: 8mm; }
.band td { width: 25%; border-top: 1px solid #1C1917; padding: 8px 12px 0 0; vertical-align: top; }
.band .num { font-family: "Plus Jakarta Sans", sans-serif; font-weight: 500; font-size: 18pt; line-height: 1; font-variant-numeric: tabular-nums; }
.band .lbl { color: #44403C; font-size: 8.5pt; margin-top: 3px; }
h2 { font-family: "Plus Jakarta Sans", sans-serif; font-weight: 500; font-size: 14pt; margin: 16px 0 8px; padding-bottom: 4px; border-bottom: 1px solid #E6E1D6; }
h3 { font-family: "Plus Jakarta Sans", sans-serif; font-weight: 500; font-size: 12pt; margin: 12px 0 4px; }
p { margin: 0 0 8px; }
.meta-row { width: 100%; border-collapse: collapse; margin: 8px 0 0; }
.meta-row td { width: 33%; border: 0; padding: 0 16px 0 0; vertical-align: top; }
.meta-row .k { color: #44403C; font-size: 8pt; font-weight: 600; }
table { width: 100%; border-collapse: collapse; margin: 4px 0 10px; font-size: 8.5pt; }
th { text-align: left; font-weight: 600; color: #44403C; padding: 6px 8px 6px 0; border-bottom: 1px solid #1C1917; background: transparent; vertical-align: top; }
td { padding: 5px 8px 5px 0; border-bottom: 1px solid #E6E1D6; vertical-align: top; }
.small { font-size: 8pt; color: #44403C; }
code, .cmd { font-family: "JetBrains Mono", monospace; font-size: 8.5pt; }
.dist { margin: 4px 0 12px; }
.dist-row { margin: 0 0 5px; }
.dist-label { display: inline-block; width: 78px; font-size: 9pt; }
.track { display: inline-block; width: 280px; height: 8px; background: #E6E1D6; vertical-align: middle; }
.track > span { display: block; height: 8px; background: #1C1917; }
.track > span.critical { background: #C98984; }
.track > span.moderate { background: #C4A36A; }
.track > span.low { background: #8AA0B8; }
.track > span.pass { background: #7DAA8C; }
.cover-logo { height: 36px; width: auto; margin-bottom: 10mm; }
table.lockup { width: auto; margin: 0 0 10mm; border-collapse: collapse; }
table.lockup td { border: 0; padding: 0; vertical-align: middle; }
.lockup-symbol { width: 34px; height: auto; display: block; }
.lockup-word { font-family: "Plus Jakarta Sans", sans-serif; font-weight: 600; font-size: 13pt; letter-spacing: -0.02em; color: #171717; padding: 0 0 0 8px; line-height: 1; }
.fact { width: 100%; border-collapse: collapse; margin: 0 0 8px; page-break-inside: avoid; }
.fact { table-layout: fixed; }
.fact th { width: 18%; font-weight: 600; color: #44403C; border-bottom: 1px solid #E6E1D6; padding: 4px 8px 4px 0; vertical-align: top; }
.fact td { width: 32%; border-bottom: 1px solid #E6E1D6; padding: 4px 8px 4px 0; vertical-align: top; }
.dist-n { display: inline-block; width: 28px; text-align: right; font-size: 9pt; }
.finding { margin: 0 0 10px; page-break-inside: avoid; }
.finding p { margin: 0 0 3px; }
.badge { font-weight: 600; font-size: 8pt; }
.critical { color: #9B2C2C; } .moderate, .warning { color: #8A5A12; } .low { color: #3D5278; } .pass, .healthy, .passed { color: #1F6B45; }
.grid { display: table; width: 100%; margin-bottom: 8px; }
.card { display: table-cell; padding-right: 12px; }
.kpi-label { color: #44403C; font-size: 8pt; }
.kpi-value { font-family: "Plus Jakarta Sans", sans-serif; font-weight: 500; font-size: 16pt; font-variant-numeric: tabular-nums; }
.bar { height: 4px; background: #E6E1D6; margin-top: 4px; }
.bar > span { display: block; height: 4px; background: #171717; }
.footer { margin-top: 16px; border-top: 1px solid #E6E1D6; padding-top: 6px; color: #57534E; font-size: 8pt; }
{{ brand_css|safe }}
</style></head><body>
<div class="hero">{% if brand_logo and not cover_logo %}<img class="logo" src="{{ brand_logo }}" alt="{{ product_name }}">{% elif not cover_logo %}<div class="brand">{{ product_name }}</div>{% endif %}<h1>{{ title }}</h1></div>
{% block meta %}
<table class="meta-row"><tr>
  <td><div class="k">Client</div><div>{{ client_name }}</div></td>
  {% if period_label %}<td><div class="k">{{ period_label }}</div><div>{{ period_text }}</div></td>{% endif %}
  <td><div class="k">Prepared for</div><div>{{ requested_by }}</div></td>
</tr></table>
{% endblock %}
{% block content %}{% endblock %}
<div class="footer">{{ product_name }}. Figures are the latest completed analysis in the selected period.</div>
</body></html>
"""

EXECUTIVE = r"""{% extends 'base' %}{% block meta %}{% endblock %}{% block content %}
<section class="cover">
  {% if custom_logo and cover_logo %}<img class="cover-logo" src="{{ cover_logo }}" alt="{{ product_name }}">{% elif symbol_logo %}<table class="lockup" role="presentation"><tr><td><img class="lockup-symbol" src="{{ symbol_logo }}" alt=""></td><td class="lockup-word">Baseline</td></tr></table>{% endif %}
  <h1>{{ client_name }}</h1>
  <table class="meta-row cover-meta"><tr>
    <td><div class="k">Period</div><div>{{ date_range.start }} to {{ date_range.end }}</div></td>
    <td><div class="k">Prepared for</div><div>{{ requested_by }}</div></td>
  </tr></table>
  <div class="grade-lockup">
    <span class="grade-letter">{{ data.effective_status|grade_label }}</span>
    <span class="grade-score">{{ data.health_score }}</span>
    <span class="grade-note">worst score of {{ data.analysed_assets }} analysed</span>
  </div>
  <table class="band"><tr>
    <td><div class="num">{{ data.total_assets }}</div><div class="lbl">Systems</div></td>
    <td><div class="num">{{ data.analysed_assets }}</div><div class="lbl">Analysed</div></td>
    <td><div class="num">{{ data.critical_findings }}</div><div class="lbl">Critical findings</div></td>
    <td><div class="num">{{ data.open_alerts }}</div><div class="lbl">Open alerts</div></td>
  </tr></table>
</section>
<h2>Executive summary</h2>
<p>{{ data.executive_narrative }}</p>
<h2>Grade distribution</h2>
<div class="dist">
{% for row in data.grade_distribution %}
<div class="dist-row"><span class="dist-label">{{ row.label }}</span><span class="track"><span class="{{ row.key }}" style="width:{{ row.percent }}%"></span></span><span class="dist-n">{{ row.count }}</span></div>
{% endfor %}
</div>
<h2>Systems</h2>
<table>
<tr><th>System</th><th>OS</th><th>Score</th><th>Grade</th><th>Last analysis</th></tr>
{% for a in data.assets %}
<tr><td>{{ a.hostname }}</td><td>{{ a.os_version or a.os_type or '-' }}</td><td>{{ a.score if a.score is not none else '-' }}</td><td class="{{ a.status }}">{{ a.status|grade_label }}</td><td>{{ a.generated_at or '-' }}</td></tr>
{% endfor %}
</table>
{% for grade in ['critical', 'moderate', 'low'] %}
{% if data.findings_by_grade[grade] %}
<h2>{{ grade|grade_label }}</h2>
{% for f in data.findings_by_grade[grade] %}
<table class="fact">
  <tr><th>Finding</th><td>{{ f.metric }} on {{ f.asset }}</td><th>Recorded</th><td>{{ f.value }}{% if f.unit %} {{ f.unit }}{% endif %}</td></tr>
  <tr><th>Threshold</th><td>{{ f.threshold }}</td><th>Why</th><td>{{ f.why }}</td></tr>
  <tr><th>Fix</th><td colspan="3">{{ f.fix_text or f.fix }}{% if f.fix_cmd %}<span class="fix-cmd"><code>{{ f.fix_cmd }}</code></span>{% endif %}</td></tr>
  {% if f.confirm %}<tr><th>Check</th><td colspan="3"><code>{{ f.confirm }}</code></td></tr>{% endif %}
</table>
{% endfor %}
{% endif %}
{% endfor %}
{% if data.passing_checks %}
<h2>Appendix. Passing checks</h2>
<table>
<tr><th>System</th><th>Check</th><th>Recorded value</th></tr>
{% for f in data.passing_checks %}
<tr><td>{{ f.asset }}</td><td>{{ f.metric }}</td><td>{{ f.value }}{% if f.unit %} {{ f.unit }}{% endif %}</td></tr>
{% endfor %}
</table>
{% endif %}
{% endblock %}"""

COMPLIANCE = r"""{% extends 'base' %}{% block content %}
<h2>Configuration, tuning and compliance</h2>
<table><tr><th>System</th><th>Grade</th><th>Coverage</th><th>Findings</th></tr>{% for r in data.compliance_rows %}<tr><td>{{ r.hostname }}</td><td>{{ r.status|grade_label }}</td><td>{{ r.coverage }}</td><td>{{ r.findings }}</td></tr>{% endfor %}</table>
<h2>Licensing and security</h2>
<table><tr><th>System</th><th>Grade</th><th>Coverage</th><th>Findings</th></tr>{% for r in data.security_rows %}<tr><td>{{ r.hostname }}</td><td>{{ r.status|grade_label }}</td><td>{{ r.coverage }}</td><td>{{ r.findings }}</td></tr>{% endfor %}</table>
{% endblock %}"""

CAPACITY = r"""{% extends 'base' %}{% block content %}
<h2>Resource capacity</h2>
<table><tr><th>System</th><th>CPU cores</th><th>Memory GB</th><th>Disk GB</th><th>Score</th></tr>{% for a in data.assets %}<tr><td>{{ a.hostname }}</td><td>{{ a.cpu_cores or '-' }}</td><td>{{ a.memory_gb or '-' }}</td><td>{{ a.disk_gb or '-' }}</td><td>{{ a.score if a.score is not none else '-' }}</td></tr>{% endfor %}</table>
{% if data.capacity_findings %}<h2>Capacity findings</h2>{% for f in data.capacity_findings %}<p><strong>{{ f.asset }}.</strong> {{ f.message }}</p>{% endfor %}{% endif %}
{% endblock %}"""

INCIDENT = r"""{% extends 'base' %}{% block content %}
<h2>Alerts in this period</h2>
<table><tr><th>Created</th><th>System</th><th>Severity</th><th>Status</th><th>Alert</th></tr>{% for a in data.alerts %}<tr><td>{{ a.created_at }}</td><td>{{ a.hostname }}</td><td>{{ a.severity|alert_label }}</td><td>{{ a.status }}</td><td>{{ a.title }}</td></tr>{% endfor %}</table>
{% endblock %}"""

CUSTOM = r"""{% extends 'base' %}{% block content %}
<h2>Systems</h2>
<table><tr><th>System</th><th>OS</th><th>Score</th><th>Grade</th></tr>{% for a in data.assets %}<tr><td>{{ a.hostname }}</td><td>{{ a.os_version or '-' }}</td><td>{{ a.score if a.score is not none else '-' }}</td><td>{{ a.status|grade_label }}</td></tr>{% endfor %}</table>
{% endblock %}"""

PERFORMANCE = r"""{% extends 'base' %}{% block content %}
<h2>{{ data.hostname }}</h2>
<p>Score {{ data.headline.score if data.headline.score is not none else '-' }}{% if data.headline.score is not none %}/100{% endif %}, grade {{ data.headline.rulebook_grade or data.headline.severity|grade_label }}. Machine {{ data.machine_id or '-' }}.</p>
{% if data.history %}<h2>Score history</h2><table><tr><th>Generated</th><th>Score</th><th>Grade</th></tr>{% for h in data.history %}<tr><td>{{ h.generated_at }}</td><td>{{ h.score if h.score is not none else '-' }}</td><td>{{ h.severity }}</td></tr>{% endfor %}</table>{% endif %}
{% for c in data.categories %}<h2>{{ c.label }}</h2>{% if c.metrics %}<table><tr><th>Check</th><th>Value</th><th>Grade</th><th>Warning</th><th>Critical</th></tr>{% for m in c.metrics %}<tr><td>{{ m.label }}</td><td>{{ m.value }}{% if m.unit %} {{ m.unit }}{% endif %}</td><td>{{ m.severity|grade_label }}</td><td>{{ m.warning if m.warning is not none else '-' }}</td><td>{{ m.critical if m.critical is not none else '-' }}</td></tr>{% endfor %}</table>{% endif %}{% endfor %}
{% endblock %}"""

TABLE = r"""{% extends 'base' %}{% block content %}
<h2>{{ data.heading }}</h2>
<p class="small">{{ data.rows|length }} row{{ '' if data.rows|length == 1 else 's' }}. {{ data.scope or '' }}</p>
{% if data.rows %}<table><tr>{% for c in data.columns %}<th>{{ c }}</th>{% endfor %}</tr>{% for r in data.rows %}<tr>{% for v in r %}<td>{{ v if v is not none else '' }}</td>{% endfor %}</tr>{% endfor %}</table>{% endif %}
{% endblock %}"""
