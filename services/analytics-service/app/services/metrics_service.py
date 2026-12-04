"""TimescaleDB metrics storage, trend queries, and rollup generation."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Sequence
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.metrics import MetricAggregate, MetricReading
from app.schemas.health import (
    HealthTrendResponse,
    TrendDatapoint,
    TrendGranularity,
)

logger = logging.getLogger("analytics.metrics_service")

# ---------------------------------------------------------------------------
# Ingestion
# ---------------------------------------------------------------------------
async def store_reading(
    session: AsyncSession,
    asset_id: UUID,
    metric_name: str,
    value: float,
    unit: str | None = None,
    timestamp: datetime | None = None,
) -> MetricReading:
    """Persist a single MetricReading into the hypertable."""
    reading = MetricReading(
        time=timestamp or datetime.now(timezone.utc),
        asset_id=asset_id,
        metric_name=metric_name.lower(),
        value=float(value),
        unit=unit,
    )
    session.add(reading)
    await session.commit()
    return reading


async def store_readings_batch(
    session: AsyncSession,
    readings: Sequence[MetricReading],
) -> int:
    """Bulk-insert MetricReadings (efficient for high-frequency ingestion)."""
    session.add_all(readings)
    await session.commit()
    return len(readings)


# ---------------------------------------------------------------------------
# Trend queries (time_bucket aggregation)
# ---------------------------------------------------------------------------
async def query_trends(
    session: AsyncSession,
    asset_id: UUID,
    metric_name: str,
    start: datetime,
    end: datetime,
    granularity: TrendGranularity = TrendGranularity.HOUR,
) -> HealthTrendResponse:
    """Query aggregated trends using TimescaleDB ``time_bucket``.

    Falls back to client-side grouping when time_bucket is unavailable
    (e.g. during local testing on plain PostgreSQL).
    """
    metric_name = metric_name.lower()
    bucket_sql = granularity.value

    # Attempt TimescaleDB-native time_bucket
    stmt = text(
        """
        SELECT
            time_bucket(:bucket, time) AS bucket,
            avg(value) AS avg_value,
            min(value) AS min_value,
            max(value) AS max_value,
            count(*)   AS sample_count
        FROM metric_readings
        WHERE asset_id = :asset_id
          AND metric_name = :metric_name
          AND time BETWEEN :start AND :end
        GROUP BY bucket
        ORDER BY bucket ASC
        """
    )

    try:
        # Savepoint so a missing time_bucket() does not abort the outer
        # transaction (the fallback previously always failed).
        async with session.begin_nested():
            result = await session.execute(
                stmt,
                {
                    "bucket": bucket_sql,
                    "asset_id": str(asset_id),
                    "metric_name": metric_name,
                    "start": start,
                    "end": end,
                },
            )
    except Exception:
        # Fallback for non-TimescaleDB environments
        logger.warning("time_bucket failed, falling back to client-side aggregation")
        return await _query_trends_fallback(session, asset_id, metric_name, start, end, granularity)

    rows = result.mappings().all()

    datapoints = [
        TrendDatapoint(
            bucket=row["bucket"],
            avg_value=round(float(row["avg_value"]), 4),
            min_value=round(float(row["min_value"]), 4),
            max_value=round(float(row["max_value"]), 4),
            sample_count=int(row["sample_count"]),
        )
        for row in rows
    ]

    total_samples = sum(dp.sample_count for dp in datapoints)

    return HealthTrendResponse(
        asset_id=asset_id,
        metric=metric_name,  # type: ignore[arg-type]
        granularity=bucket_sql,
        datapoints=datapoints,
        total_samples=total_samples,
    )


async def _query_trends_fallback(
    session: AsyncSession,
    asset_id: UUID,
    metric_name: str,
    start: datetime,
    end: datetime,
    granularity: TrendGranularity,
) -> HealthTrendResponse:
    """Client-side bucketing for environments without TimescaleDB."""
    # Map granularity to a timedelta
    bucket_map = {
        "1 minute": timedelta(minutes=1),
        "5 minutes": timedelta(minutes=5),
        "15 minutes": timedelta(minutes=15),
        "1 hour": timedelta(hours=1),
        "1 day": timedelta(days=1),
    }
    delta = bucket_map.get(granularity.value, timedelta(hours=1))

    stmt = (
        select(MetricReading)
        .where(
            MetricReading.asset_id == asset_id,
            MetricReading.metric_name == metric_name,
            MetricReading.time >= start,
            MetricReading.time <= end,
        )
        .order_by(MetricReading.time.asc())
    )

    result = await session.execute(stmt)
    rows = result.scalars().all()

    from collections import defaultdict
    buckets: dict[datetime, list[float]] = defaultdict(list)

    for row in rows:
        # Truncate to bucket boundary
        ts = row.time
        if delta.days == 1:
            bucket = datetime(ts.year, ts.month, ts.day, tzinfo=ts.tzinfo)
        elif delta.total_seconds() == 3600:
            bucket = datetime(ts.year, ts.month, ts.day, ts.hour, tzinfo=ts.tzinfo)
        elif delta.total_seconds() == 300:
            minute = (ts.minute // 5) * 5
            bucket = datetime(ts.year, ts.month, ts.day, ts.hour, minute, tzinfo=ts.tzinfo)
        elif delta.total_seconds() == 60:
            bucket = datetime(ts.year, ts.month, ts.day, ts.hour, ts.minute, tzinfo=ts.tzinfo)
        else:
            # Generic fallback: use seconds since epoch
            epoch = int(ts.timestamp())
            bucket_seconds = int(delta.total_seconds())
            bucket_ts = (epoch // bucket_seconds) * bucket_seconds
            bucket = datetime.fromtimestamp(bucket_ts, tz=timezone.utc)
        buckets[bucket].append(row.value)

    datapoints = [
        TrendDatapoint(
            bucket=bucket,
            avg_value=round(sum(values) / len(values), 4),
            min_value=round(min(values), 4),
            max_value=round(max(values), 4),
            sample_count=len(values),
        )
        for bucket, values in sorted(buckets.items())
    ]

    return HealthTrendResponse(
        asset_id=asset_id,
        metric=metric_name,  # type: ignore[arg-type]
        granularity=granularity.value,
        datapoints=datapoints,
        total_samples=sum(dp.sample_count for dp in datapoints),
    )


# ---------------------------------------------------------------------------
# Rollup / aggregate generation
# ---------------------------------------------------------------------------
async def generate_aggregates(
    session: AsyncSession,
    asset_id: UUID,
    metric_name: str,
    start: datetime,
    end: datetime,
    bucket_width: str = "1 hour",
) -> list[MetricAggregate]:
    """Compute and store aggregated buckets for a given time range.

    Typically invoked by the background recalculation job.
    """
    metric_name = metric_name.lower()

    stmt = text(
        """
        SELECT
            time_bucket(:bucket, time) AS bucket,
            avg(value) AS avg_value,
            min(value) AS min_value,
            max(value) AS max_value,
            count(*)   AS sample_count
        FROM metric_readings
        WHERE asset_id = :asset_id
          AND metric_name = :metric_name
          AND time BETWEEN :start AND :end
        GROUP BY bucket
        ORDER BY bucket ASC
        """
    )

    result = await session.execute(
        stmt,
        {
            "bucket": bucket_width,
            "asset_id": str(asset_id),
            "metric_name": metric_name,
            "start": start,
            "end": end,
        },
    )
    rows = result.mappings().all()

    aggregates = [
        MetricAggregate(
            time=row["bucket"],
            asset_id=asset_id,
            metric_name=metric_name,
            avg_value=round(float(row["avg_value"]), 4),
            min_value=round(float(row["min_value"]), 4),
            max_value=round(float(row["max_value"]), 4),
            count=int(row["sample_count"]),
        )
        for row in rows
    ]

    if aggregates:
        session.add_all(aggregates)
        await session.commit()

    return aggregates


# ---------------------------------------------------------------------------
# Latest reading helpers
# ---------------------------------------------------------------------------
async def get_latest_reading(
    session: AsyncSession,
    asset_id: UUID,
    metric_name: str,
) -> MetricReading | None:
    """Return the most recent MetricReading for an asset + metric."""
    result = await session.execute(
        select(MetricReading)
        .where(
            MetricReading.asset_id == asset_id,
            MetricReading.metric_name == metric_name.lower(),
        )
        .order_by(MetricReading.time.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_metric_names_for_asset(
    session: AsyncSession,
    asset_id: UUID,
) -> list[str]:
    """List all distinct metric names recorded for an asset."""
    result = await session.execute(
        select(MetricReading.metric_name)
        .where(MetricReading.asset_id == asset_id)
        .distinct()
    )
    return [row[0] for row in result.all()]
