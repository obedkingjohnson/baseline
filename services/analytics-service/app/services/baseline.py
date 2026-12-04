"""Baseline detection (BRD): learn each asset's normal range per metric
from its own history, then flag readings that fall outside it.

A baseline is the mean, standard deviation, 95th percentile and range of a
metric over a rolling window (default 14 days, at least ``MIN_SAMPLES``
readings). A reading is anomalous when its z-score against the baseline is
at least the threshold (default 3). Metrics with no spread (stddev 0) only
flag readings that differ from the constant value.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

MIN_SAMPLES = 5

_COMPUTE = text("""
    SELECT metric_name, avg(value) AS mean, coalesce(stddev_samp(value), 0) AS stddev,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY value) AS p95,
           min(value) AS min_value, max(value) AS max_value, count(*) AS n
    FROM metric_readings
    WHERE asset_id = :asset AND time >= :since
    GROUP BY metric_name
    HAVING count(*) >= :min_samples
""")

_UPSERT = text("""
    INSERT INTO metric_baselines (asset_id, metric_name, mean, stddev, p95, min_value, max_value,
                                  sample_count, window_days, computed_at)
    VALUES (:asset, :metric_name, :mean, :stddev, :p95, :min_value, :max_value, :n, :window, :now)
    ON CONFLICT (asset_id, metric_name) DO UPDATE SET
        mean = EXCLUDED.mean, stddev = EXCLUDED.stddev, p95 = EXCLUDED.p95,
        min_value = EXCLUDED.min_value, max_value = EXCLUDED.max_value,
        sample_count = EXCLUDED.sample_count, window_days = EXCLUDED.window_days,
        computed_at = EXCLUDED.computed_at
""")


def _row(r) -> Dict[str, Any]:
    d = dict(r._mapping)
    for k, v in list(d.items()):
        if isinstance(v, datetime):
            d[k] = v.isoformat()
        elif isinstance(v, UUID):
            d[k] = str(v)
    return d


async def compute_baselines(session: AsyncSession, asset_id: UUID, window_days: int = 14) -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    rows = (await session.execute(_COMPUTE, {"asset": asset_id, "since": now - timedelta(days=window_days),
                                             "min_samples": MIN_SAMPLES})).all()
    for r in rows:
        await session.execute(_UPSERT, {**dict(r._mapping), "asset": asset_id, "window": window_days, "now": now})
    await session.commit()
    return await list_baselines(session, asset_id)


async def list_baselines(session: AsyncSession, asset_id: UUID) -> List[Dict[str, Any]]:
    rows = (await session.execute(text(
        "SELECT * FROM metric_baselines WHERE asset_id = :asset ORDER BY metric_name"), {"asset": asset_id})).all()
    return [_row(r) for r in rows]


async def detect_anomalies(session: AsyncSession, asset_id: UUID, hours: int = 24,
                           z_threshold: float = 3.0) -> List[Dict[str, Any]]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = (await session.execute(text("""
        SELECT r.time, r.metric_name, r.value, r.unit, b.mean, b.stddev, b.p95
        FROM metric_readings r JOIN metric_baselines b
          ON b.asset_id = r.asset_id AND b.metric_name = r.metric_name
        WHERE r.asset_id = :asset AND r.time >= :since
        ORDER BY r.time DESC
    """), {"asset": asset_id, "since": since})).all()
    out = []
    for r in rows:
        mean, sd, value = float(r.mean), float(r.stddev), float(r.value)
        if sd > 0:
            z = (value - mean) / sd
            anomalous = abs(z) >= z_threshold
        else:
            z = 0.0 if value == mean else float("inf")
            anomalous = value != mean
        if anomalous:
            out.append({"time": r.time.isoformat(), "metric_name": r.metric_name, "value": value,
                        "unit": r.unit, "baseline_mean": mean, "baseline_stddev": sd,
                        "z_score": None if z == float("inf") else round(z, 2),
                        "direction": "above" if value > mean else "below"})
    return out
