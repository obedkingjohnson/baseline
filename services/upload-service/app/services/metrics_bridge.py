"""Push numeric diagnostic metrics to analytics-service as time-series
readings, so baselines and anomaly detection have history to work from."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)
MAX_NAME = 32


def metric_key(category: str, metric: str) -> str:
    name = f"{category}.{metric}"
    if len(name) <= MAX_NAME:
        return name
    digest = hashlib.sha1(name.encode()).hexdigest()[:6]
    return f"{name[:MAX_NAME - 7]}~{digest}"


def extract_readings(parsed: Optional[Dict[str, Any]], when: datetime) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    cats = (parsed or {}).get("categories") or {}
    if not isinstance(cats, dict):
        return out
    for cat, body in cats.items():
        metrics = (body or {}).get("metrics") if isinstance(body, dict) else None
        if not isinstance(metrics, dict):
            continue
        for name, m in metrics.items():
            value = m.get("value") if isinstance(m, dict) else m
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            out.append({"metric_name": metric_key(str(cat), str(name)), "value": float(value),
                        "unit": (m.get("unit") if isinstance(m, dict) else None), "time": when.isoformat()})
    return out


async def push_metric_readings(asset_id: str, parsed: Optional[Dict[str, Any]], when: datetime,
                               settings: Any) -> int:
    readings = extract_readings(parsed, when)
    if not readings or not asset_id:
        return 0
    from services.shared.internal_auth import internal_headers

    url = getattr(settings, "analytics_service_url", "http://analytics-service:8003")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(f"{url}/api/v1/health/internal/readings",
                                  json={"asset_id": asset_id, "readings": readings},
                                  headers=internal_headers(settings))
        if r.status_code >= 400:
            logger.warning("metric push rejected for asset %s: %s", asset_id, r.status_code)
            return 0
    except Exception as exc:
        logger.warning("metric push failed for asset %s: %s", asset_id, exc)
        return 0
    return len(readings)
