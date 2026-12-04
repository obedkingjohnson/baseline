"""Report builder: user-designed reports made of ordered blocks.

A layout is a list of blocks the user arranges by drag and drop in the
Reports page. Each block reads from the same data set as the built-in
templates (``gather_data``, under the caller's RLS context), so a custom
report can never show another tenant's data.

Block types
-----------
kpi      one headline number              options: metric
table    rows from a data set             options: dataset, columns[], limit
chart    horizontal bar chart             options: series
text     a paragraph written by the user  options: body
findings top warning/critical findings    options: limit
recommendations  generated recommendations
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List

MAX_BLOCKS = 40
MAX_TEXT = 4000

KPIS: Dict[str, str] = {
    "health_score": "Overall health",
    "total_assets": "Assets",
    "analysed_assets": "Analysed assets",
    "open_alerts": "Open alerts",
    "critical_alerts": "Critical alerts",
    "coverage_percent": "Coverage %",
}

DATASETS: Dict[str, Dict[str, Any]] = {
    "assets": {"key": "assets", "label": "Assets",
               "columns": ["hostname", "system_type", "os_version", "status", "score", "cpu_cores",
                           "memory_gb", "disk_gb", "generated_at"]},
    "alerts": {"key": "alerts", "label": "Alerts",
               "columns": ["created_at", "hostname", "severity", "status", "title", "resolved_at"]},
    "categories": {"key": "category_summary", "label": "Health categories",
                   "columns": ["label", "critical", "moderate", "low", "pass", "not_assessed", "healthy", "warning", "healthy_percent"]},
}

SERIES: Dict[str, str] = {
    "alerts_by_severity": "Alerts by severity",
    "alerts_by_status": "Alerts by status",
    "category_health": "Passing % by category",
    "asset_scores": "Health score by asset",
}

TYPES = ("kpi", "table", "chart", "text", "findings", "recommendations")


class BlockError(ValueError):
    pass


def catalog() -> Dict[str, Any]:
    return {
        "types": list(TYPES),
        "kpis": [{"key": k, "label": v} for k, v in KPIS.items()],
        "datasets": [{"key": k, "label": v["label"], "columns": v["columns"]} for k, v in DATASETS.items()],
        "series": [{"key": k, "label": v} for k, v in SERIES.items()],
        "max_blocks": MAX_BLOCKS,
    }


def _limit(v: Any, default: int, hi: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(1, min(n, hi))


def validate_blocks(blocks: Any) -> List[Dict[str, Any]]:
    """Normalise and validate a layout. Raises BlockError with a clear message."""
    if not isinstance(blocks, list):
        raise BlockError("blocks must be a list")
    if len(blocks) > MAX_BLOCKS:
        raise BlockError(f"a report can have at most {MAX_BLOCKS} blocks")
    out = []
    for i, b in enumerate(blocks):
        if not isinstance(b, dict):
            raise BlockError(f"block {i + 1} is not an object")
        t = b.get("type")
        if t not in TYPES:
            raise BlockError(f"block {i + 1}: unknown type {t!r}")
        o = b.get("options") or {}
        if not isinstance(o, dict):
            raise BlockError(f"block {i + 1}: options must be an object")
        title = str(b.get("title") or "")[:120]
        clean: Dict[str, Any] = {}
        if t == "kpi":
            if o.get("metric") not in KPIS:
                raise BlockError(f"block {i + 1}: choose a metric")
            clean["metric"] = o["metric"]
        elif t == "table":
            ds = DATASETS.get(o.get("dataset"))
            if not ds:
                raise BlockError(f"block {i + 1}: choose a data set")
            cols = [c for c in (o.get("columns") or ds["columns"]) if c in ds["columns"]]
            if not cols:
                raise BlockError(f"block {i + 1}: choose at least one column")
            clean.update(dataset=o["dataset"], columns=cols, limit=_limit(o.get("limit"), 50, 500))
        elif t == "chart":
            if o.get("series") not in SERIES:
                raise BlockError(f"block {i + 1}: choose a chart series")
            clean["series"] = o["series"]
        elif t == "text":
            body = str(o.get("body") or "").strip()
            if not body:
                raise BlockError(f"block {i + 1}: text is empty")
            clean["body"] = body[:MAX_TEXT]
        elif t == "findings":
            clean["limit"] = _limit(o.get("limit"), 10, 100)
        out.append({"id": str(b.get("id") or uuid.uuid4()), "type": t, "title": title, "options": clean})
    return out


def _series(name: str, data: Dict[str, Any]) -> List[Dict[str, Any]]:
    alerts = data.get("alerts") or []
    if name == "alerts_by_severity":
        keys = (("critical", "Critical"), ("warning", "Moderate"), ("informational", "Informational"))
        return [{"label": label, "value": sum(1 for a in alerts if a.get("severity") == key)} for key, label in keys]
    if name == "alerts_by_status":
        keys = ("open", "acknowledged", "escalated", "resolved")
        return [{"label": k, "value": sum(1 for a in alerts if a.get("status") == k)} for k in keys]
    if name == "category_health":
        return [{"label": c["label"], "value": c.get("healthy_percent", 0)} for c in data.get("category_summary") or []
                if c.get("assessed")]
    return [{"label": a.get("hostname"), "value": a.get("score")} for a in data.get("assets") or []
            if a.get("score") is not None]


def resolve(blocks: List[Dict[str, Any]], data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Attach the data each block shows."""
    out = []
    for b in blocks:
        t, o = b["type"], b["options"]
        r = dict(b)
        if t == "kpi":
            r["label"] = b["title"] or KPIS[o["metric"]]
            r["value"] = data.get(o["metric"], 0)
        elif t == "table":
            ds = DATASETS[o["dataset"]]
            rows = (data.get(ds["key"]) or [])[: o["limit"]]
            r["label"] = b["title"] or ds["label"]
            r["columns"] = o["columns"]
            r["rows"] = [[row.get(c) for c in o["columns"]] for row in rows]
        elif t == "chart":
            pts = _series(o["series"], data)
            top = max([p["value"] or 0 for p in pts] + [1])
            r["label"] = b["title"] or SERIES[o["series"]]
            r["points"] = [{**p, "pct": round((p["value"] or 0) * 100 / top)} for p in pts]
        elif t == "text":
            r["label"] = b["title"]
            r["body"] = o["body"]
        elif t == "findings":
            r["label"] = b["title"] or "Top findings"
            r["entries"] = (data.get("top_findings") or [])[: o["limit"]]
        elif t == "recommendations":
            r["label"] = b["title"] or "Recommendations"
            r["entries"] = data.get("recommendations") or []
        out.append(r)
    return out


TEMPLATE = r"""{% extends 'base' %}{% block content %}
{% for b in blocks %}
{% if b.type == 'kpi' %}<div class="card" style="display:inline-block;width:23%;margin:0 1% 8px 0;vertical-align:top"><div class="kpi-label">{{ b.label }}</div><div class="kpi-value">{{ b.value }}</div></div>
{% elif b.type == 'table' %}<h2>{{ b.label }}</h2><table><tr>{% for c in b.columns %}<th>{{ c.replace('_',' ')|capitalize }}</th>{% endfor %}</tr>{% for row in b.rows %}<tr>{% for v in row %}<td>{{ ' - ' if v is none else v }}</td>{% endfor %}</tr>{% else %}<tr><td colspan="{{ b.columns|length }}" class="muted">No data in this period.</td></tr>{% endfor %}</table>
{% elif b.type == 'chart' %}<h2>{{ b.label }}</h2>{% for p in b.points %}<div style="margin:4px 0"><div class="small">{{ p.label }} <strong>{{ p.value }}</strong></div><div class="bar"><span style="width:{{ p.pct }}%"></span></div></div>{% else %}<p class="muted">No data in this period.</p>{% endfor %}
{% elif b.type == 'text' %}{% if b.label %}<h2>{{ b.label }}</h2>{% endif %}{% for para in b.body.split('\n\n') %}<p>{{ para }}</p>{% endfor %}
{% elif b.type == 'findings' %}<h2>{{ b.label }}</h2>{% for f in b.entries %}<div class="finding {{ f.severity }}"><strong>{{ f.asset }}</strong> · {{ f.message }}</div>{% else %}<p class="muted">No moderate, low or critical findings.</p>{% endfor %}
{% elif b.type == 'recommendations' %}<h2>{{ b.label }}</h2>{% for r in b.entries %}<div class="rec">{{ r }}</div>{% endfor %}
{% endif %}{% endfor %}
{% endblock %}"""
