"""Seasonal baselines, disk forecasts, and plain-language explanations.

An optional LLM is used only when LLM_API_BASE and LLM_API_KEY are set.
The rule text is always available and is what the API returns if the model
is not configured or does not answer.
"""

from __future__ import annotations

import math
import os
from datetime import datetime

RULES = {
    "cpu.used_pct": "CPU is outside its usual hour. Check the top processes on the Live tab, then any deploy or batch job that started at the same time.",
    "mem.used_pct": "Memory is outside its usual hour. Look for a process whose resident set grew, and confirm swap is not climbing with it.",
    "swap.used_pct": "Paging is outside its usual hour. Free memory or stop the process that is pushing pages out. On AIX, check paging space with lsps.",
    "disk.used_pct": "Disk usage is outside its usual hour, or it is climbing toward full. Clear logs and old captures, then extend the volume if the forecast is soon.",
    "fs.used_pct": "A filesystem is outside its usual hour. Identify the mount from the series and clear or grow that filesystem.",
    "load.1m": "Load is outside its usual hour. Compare it with CPU. A high load with idle CPU often means processes are waiting on disk.",
    "net.rx_bps": "Inbound traffic is outside its usual hour. Confirm the conversation is expected before treating it as a fault.",
    "agent.offline": "The agent stopped checking in. Confirm the host is up, the service is running, and the credential has not been revoked.",
}


def hour_of_week(moment: datetime) -> int:
    return moment.weekday() * 24 + moment.hour


def seasonal_baseline(points: list[tuple[datetime, float]]) -> dict[int, tuple[float, float]]:
    buckets: dict[int, list[float]] = {}
    for moment, value in points:
        buckets.setdefault(hour_of_week(moment), []).append(value)
    stats = {}
    for key, values in buckets.items():
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        stats[key] = (mean, math.sqrt(variance))
    return stats


def find_anomalies(points: list[tuple[datetime, float]], *, sensitivity: float = 3.0) -> list[dict]:
    stats = seasonal_baseline(points)
    found = []
    for moment, value in points:
        mean, stddev = stats.get(hour_of_week(moment), (None, None))
        if mean is None or not stddev:
            continue
        if abs(value - mean) > sensitivity * stddev:
            found.append({
                "time": moment.isoformat(),
                "value": value,
                "mean": round(mean, 3),
                "stddev": round(stddev, 3),
            })
    return found


def days_until_full(points: list[tuple[datetime, float]], *, full: float = 100.0) -> float | None:
    """Linear forecast. None when usage is not rising."""
    if len(points) < 2:
        return None
    origin = points[0][0].timestamp()
    xs = [(moment.timestamp() - origin) / 86400 for moment, _value in points]
    ys = [value for _moment, value in points]
    count = len(xs)
    mean_x = sum(xs) / count
    mean_y = sum(ys) / count
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    denominator = sum((x - mean_x) ** 2 for x in xs)
    if denominator == 0 or numerator <= 0:
        return None
    slope = numerator / denominator
    intercept = mean_y - slope * mean_x
    if slope <= 0:
        return None
    crossing = (full - intercept) / slope
    remaining = crossing - xs[-1]
    if remaining < 0:
        return 0.0
    return round(remaining, 2)


def explain(metric: str, *, value: float | None = None, kind: str = "anomaly") -> dict:
    """Rule text, replaced by a model answer only when one is configured and responds."""
    fallback = RULES.get(metric, "Compare this value with the same hour in previous weeks and with the last change on the host.")
    if value is not None:
        fallback = f"{fallback} The latest value is {value:.1f}."
    model = _ask_model(metric, value, kind, fallback)
    return {"metric": metric, "kind": kind, "source": "model" if model else "rules", "text": model or fallback}


def _ask_model(metric: str, value: float | None, kind: str, fallback: str) -> str | None:
    base = os.getenv("LLM_API_BASE", "").strip()
    key = os.getenv("LLM_API_KEY", "").strip()
    if not base or not key:
        return None
    model = os.getenv("LLM_MODEL", "").strip() or "gpt-4o-mini"
    try:
        import httpx
        response = httpx.post(
            base.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": [{
                    "role": "user",
                    "content": (
                        f"Explain this {kind} on {metric} (value {value}) for an operator. "
                        f"Two short sentences. A safe fallback is: {fallback}"
                    ),
                }],
            },
            timeout=8.0,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return None
