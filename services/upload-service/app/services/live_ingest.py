"""Decode a gzipped live batch and store it in the metrics database.

The always-on agent is the only caller. Authentication and the live-monitoring
switch are checked by the route before this runs.
"""

from __future__ import annotations

import gzip
import json
import math
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.collect_ingest import CollectError

_METRIC = re.compile(r"^[A-Za-z_:][A-Za-z0-9_:.]{0,127}$")
_SERIES = re.compile(r"^[A-Za-z0-9_.:/=,@+\-]{0,160}$")
_NAME = re.compile(r"^[\w .:@/\-]{1,128}$")
MAX_BYTES = 2_000_000
MAX_SAMPLES = 480
MAX_METRICS = 400
MAX_PROCESSES = 20


def decode_live_body(raw: bytes, encoding: str | None, *, now: datetime | None = None) -> list[dict]:
    if len(raw) > MAX_BYTES:
        raise CollectError(413, "The metric payload is too large.")
    if (encoding or "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except OSError as exc:
            raise CollectError(422, "The compressed payload could not be read.") from exc
    if len(raw) > MAX_BYTES:
        raise CollectError(413, "The metric payload is too large.")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CollectError(422, "The metric payload is not valid JSON.") from exc
    samples = payload.get("samples") if isinstance(payload, dict) else None
    if not isinstance(samples, list) or not samples or len(samples) > MAX_SAMPLES:
        raise CollectError(422, "Send between 1 and 480 samples.")
    moment = now or datetime.now(timezone.utc)
    cleaned = []
    for sample in samples:
        if not isinstance(sample, dict):
            raise CollectError(422, "Each sample must be an object.")
        when = _time(sample.get("time"), moment)
        metrics = []
        for point in (sample.get("metrics") or [])[:MAX_METRICS]:
            if not isinstance(point, dict):
                continue
            name = str(point.get("name") or "")
            series = str(point.get("series") or "")
            if not _METRIC.match(name) or not _SERIES.match(series):
                continue
            try:
                value = float(point.get("value"))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(value):
                continue
            unit = str(point.get("unit") or "")[:32] or None
            metrics.append({"name": name, "series": series, "value": value, "unit": unit})
        processes = []
        for row in (sample.get("processes") or [])[:MAX_PROCESSES]:
            if not isinstance(row, dict) or not _NAME.match(str(row.get("name") or "")):
                continue
            try:
                processes.append({
                    "pid": int(row.get("pid") or 0),
                    "name": str(row["name"])[:128],
                    "cpu_pct": float(row.get("cpu_pct") or 0),
                    "mem_pct": float(row.get("mem_pct") or 0),
                    "rss_bytes": float(row.get("rss_bytes") or 0),
                })
            except (TypeError, ValueError):
                continue
        if metrics or processes:
            cleaned.append({"time": when, "metrics": metrics, "processes": processes})
    if not cleaned:
        raise CollectError(422, "The batch did not contain any metrics.")
    return cleaned


def _time(value, now: datetime) -> datetime:
    if not isinstance(value, str) or not value:
        raise CollectError(422, "Each sample needs a time.")
    text_value = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text_value)
    except ValueError as exc:
        raise CollectError(422, "A sample time is not a valid timestamp.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    parsed = parsed.astimezone(timezone.utc)
    if parsed > now + timedelta(minutes=10) or parsed < now - timedelta(days=14):
        raise CollectError(422, "A sample time is outside the accepted window.")
    return parsed


async def store_live_batch(session: AsyncSession, *, asset_id: str, client_id: str, samples: list[dict]) -> dict:
    await session.execute(text("""
        INSERT INTO metric_asset_tenants (asset_id, client_id, updated_at)
        VALUES (CAST(:asset AS uuid), CAST(:client AS uuid), now())
        ON CONFLICT (asset_id) DO UPDATE SET client_id = EXCLUDED.client_id, updated_at = now()
        WHERE metric_asset_tenants.client_id IS DISTINCT FROM EXCLUDED.client_id
    """), {"asset": asset_id, "client": client_id})
    metric_rows = []
    process_rows = []
    for sample in samples:
        for point in sample["metrics"]:
            metric_rows.append({
                "time": sample["time"], "asset": asset_id, "metric": point["name"],
                "series": point["series"], "value": point["value"], "unit": point["unit"],
            })
        for row in sample["processes"]:
            process_rows.append({
                "time": sample["time"], "asset": asset_id, "pid": row["pid"], "name": row["name"],
                "cpu": row["cpu_pct"], "mem": row["mem_pct"], "rss": row["rss_bytes"],
            })
    if metric_rows:
        await session.execute(text("""
            INSERT INTO live_samples (time, asset_id, metric, series_key, value, unit)
            VALUES (:time, CAST(:asset AS uuid), :metric, :series, :value, :unit)
            ON CONFLICT (time, asset_id, metric, series_key)
            DO UPDATE SET value = EXCLUDED.value, unit = EXCLUDED.unit
        """), metric_rows)
    if process_rows:
        await session.execute(text("""
            INSERT INTO live_processes (time, asset_id, pid, name, cpu_pct, mem_pct, rss_bytes)
            VALUES (:time, CAST(:asset AS uuid), :pid, :name, :cpu, :mem, :rss)
            ON CONFLICT (time, asset_id, pid, name)
            DO UPDATE SET cpu_pct = EXCLUDED.cpu_pct, mem_pct = EXCLUDED.mem_pct, rss_bytes = EXCLUDED.rss_bytes
        """), process_rows)
    return {"metrics": len(metric_rows), "processes": len(process_rows)}
