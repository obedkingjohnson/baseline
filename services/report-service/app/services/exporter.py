"""Report data export in CSV, Excel (xlsx) and JSON (BRD: report export).

Exports use the same data set as the PDF (``gather_data``), read live under
the caller's row-level security context, so a tenant can only ever export
its own data.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime
from typing import Any, Dict, List, Tuple

ASSET_COLUMNS = ["hostname", "system_type", "os_version", "status", "score", "cpu_cores", "memory_gb",
                 "disk_gb", "generated_at"]
ALERT_COLUMNS = ["created_at", "hostname", "severity", "status", "title", "resolved_at"]
FINDING_COLUMNS = ["asset", "severity", "category", "message"]
CATEGORY_COLUMNS = ["label", "critical", "moderate", "low", "pass", "not_assessed", "assessed", "healthy", "warning", "healthy_percent"]

SECTIONS = {
    "assets": ("assets", ASSET_COLUMNS),
    "alerts": ("alerts", ALERT_COLUMNS),
    "findings": ("top_findings", FINDING_COLUMNS),
    "categories": ("category_summary", CATEGORY_COLUMNS),
}
FORMATS = ("csv", "xlsx", "json")


def _cell(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, (dict, list)):
        return json.dumps(v, default=str)
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        # Neutralise spreadsheet formula injection from collected data.
        return "'" + v
    return v


def _rows(data: Dict[str, Any], section: str) -> Tuple[List[str], List[List[Any]]]:
    key, cols = SECTIONS[section]
    return cols, [[_cell(item.get(c)) for c in cols] for item in data.get(key) or []]


def summary(data: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("client_name", "period", "total_assets", "analysed_assets", "health_score", "effective_status",
            "coverage_percent", "open_alerts", "critical_alerts", "resolved_alerts", "total_alerts",
            "alert_breakdown", "recommendations")
    return {k: data.get(k) for k in keys}


def build_export(data: Dict[str, Any], fmt: str, section: str = "assets") -> Tuple[bytes, str, str]:
    """Return (content, media type, file extension)."""
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {', '.join(FORMATS)}")
    if fmt == "json":
        body = {"summary": summary(data)}
        for name, (key, cols) in SECTIONS.items():
            body[name] = [{c: item.get(c) for c in cols} for item in data.get(key) or []]
        return json.dumps(body, default=str, indent=2).encode(), "application/json", "json"
    if fmt == "csv":
        if section not in SECTIONS:
            raise ValueError(f"section must be one of {', '.join(SECTIONS)}")
        cols, rows = _rows(data, section)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        w.writerows(rows)
        return buf.getvalue().encode("utf-8-sig"), "text/csv", "csv"

    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    for k, v in summary(data).items():
        ws.append([k.replace("_", " ").title(), _cell(v)])
    for name in SECTIONS:
        sheet = wb.create_sheet(name.title())
        cols, rows = _rows(data, name)
        sheet.append([c.replace("_", " ").title() for c in cols])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for r in rows:
            sheet.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
