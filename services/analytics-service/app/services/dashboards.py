"""Saved dashboards. Templates live in code so every install has the same starting points."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

PANEL_TYPES = {"line", "area", "bar", "stat", "gauge", "table", "heatmap", "topn"}
AGGREGATIONS = {"avg", "min", "max", "last"}
PRESETS = {"15m", "1h", "6h", "24h", "7d", "30d", "custom"}
LIVE_PRESETS = {"15m", "1h", "6h"}
REFRESH = {0, 5, 15, 30, 60}


def _panel(raw: dict, index: int) -> dict:
    if not isinstance(raw, dict) or raw.get("type") not in PANEL_TYPES:
        raise ValueError("Each panel needs a known chart type.")
    layout = raw.get("layout") if isinstance(raw.get("layout"), dict) else {}
    thresholds = []
    for item in (raw.get("thresholds") or [])[:5]:
        if isinstance(item, dict) and isinstance(item.get("value"), (int, float)):
            thresholds.append({"value": float(item["value"]), "color": str(item.get("color") or "#B91C1C")[:16]})
    return {
        "id": str(raw.get("id") or f"p{index}")[:40],
        "type": raw["type"],
        "title": str(raw.get("title") or "Panel")[:80],
        "metric": str(raw.get("metric") or "cpu.used_pct")[:128],
        "aggregation": raw.get("aggregation") if raw.get("aggregation") in AGGREGATIONS else "avg",
        "assets": [str(item)[:64] for item in (raw.get("assets") or [])][:50],
        "clients": [str(item)[:64] for item in (raw.get("clients") or [])][:50],
        "thresholds": thresholds,
        "layout": {
            "x": _bound(layout.get("x"), 0, 11, 0),
            "y": _bound(layout.get("y"), 0, 80, index * 4),
            "w": _bound(layout.get("w"), 2, 12, 4),
            "h": _bound(layout.get("h"), 2, 12, 4),
        },
    }


def _bound(value, low: int, high: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return min(high, max(low, number))


def validate_document(raw) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("A dashboard document is an object.")
    panels = raw.get("panels") or []
    if not isinstance(panels, list) or len(panels) > 40:
        raise ValueError("A dashboard can hold up to 40 panels.")
    time = raw.get("time") if isinstance(raw.get("time"), dict) else {}
    preset = time.get("preset") if time.get("preset") in PRESETS else "1h"
    try:
        refresh = int(raw.get("refresh") or 0)
    except (TypeError, ValueError):
        refresh = 0
    if refresh not in REFRESH or preset not in LIVE_PRESETS:
        refresh = 0
    variables = raw.get("variables") if isinstance(raw.get("variables"), dict) else {}
    return {
        "time": {"preset": preset, "from": time.get("from"), "to": time.get("to")},
        "refresh": refresh,
        "variables": {"client": str(variables.get("client") or "")[:64], "asset": str(variables.get("asset") or "")[:64]},
        "panels": [_panel(panel, index) for index, panel in enumerate(panels)],
    }


def _layout(index: int, width: int = 6) -> dict:
    return {"x": 0 if index % 2 == 0 else 6, "y": (index // 2) * 4, "w": width, "h": 4}


def _panels(specs: list[tuple[str, str, str]]) -> list[dict]:
    return [
        {"id": f"p{index}", "type": kind, "title": title, "metric": metric, "aggregation": "avg",
         "layout": _layout(index, 12 if kind in {"table", "heatmap"} else 6)}
        for index, (kind, title, metric) in enumerate(specs)
    ]


def templates() -> list[dict]:
    host = [
        ("stat", "CPU", "cpu.used_pct"),
        ("gauge", "Memory", "mem.used_pct"),
        ("line", "CPU", "cpu.used_pct"),
        ("area", "Memory", "mem.used_pct"),
        ("line", "Swap", "swap.used_pct"),
        ("line", "Disk", "disk.used_pct"),
        ("bar", "Load", "load.1m"),
        ("line", "Network in", "net.rx_bps"),
        ("table", "Filesystems", "fs.used_pct"),
        ("topn", "Busiest series", "fs.used_pct"),
        ("heatmap", "CPU by hour", "cpu.used_pct"),
    ]
    return [
        {"key": "fleet", "name": "Fleet", "description": "Current CPU, memory and disk across the assets you can see.",
         "document": validate_document({"time": {"preset": "1h"}, "refresh": 15, "panels": _panels([
             ("stat", "CPU", "cpu.used_pct"), ("stat", "Memory", "mem.used_pct"),
             ("stat", "Disk", "disk.used_pct"), ("table", "Fleet", "cpu.used_pct"),
         ])})},
        {"key": "linux", "name": "Linux host", "description": "Host metrics for a Linux asset.",
         "document": validate_document({"time": {"preset": "1h"}, "refresh": 15, "panels": _panels(host)})},
        {"key": "windows", "name": "Windows host", "description": "Host metrics for a Windows asset.",
         "document": validate_document({"time": {"preset": "1h"}, "refresh": 15, "panels": _panels(host)})},
        {"key": "aix", "name": "AIX/VIOS host", "description": "Host metrics for an AIX or VIOS asset, including paging.",
         "document": validate_document({"time": {"preset": "1h"}, "refresh": 15, "panels": _panels(host)})},
    ]


def template_by_key(key: str) -> dict | None:
    return next((item for item in templates() if item["key"] == key), None)


def new_id() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)
