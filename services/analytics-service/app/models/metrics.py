"""TimescaleDB hypertable models for the metrics DB."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from services.shared.models.base import Base


# ---------------------------------------------------------------------------
# MetricReading  -- raw time-series data (hypertable, 1-day chunks)
# ---------------------------------------------------------------------------
class MetricReading(Base):
    """Individual metric sample ingested from monitoring agents."""

    __tablename__ = "metric_readings"

    # TimescaleDB hypertable requires a non-partitioned primary key or
    # a composite key that includes the time column.  We use (time, asset_id,
    # metric_name) as the PK so ingestion stays fast.
    time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        primary_key=True,
        nullable=False,
    )
    # No FK: assets live in baseline_metadata, this table in baseline_metrics.
    asset_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        nullable=False,
    )
    metric_name: Mapped[str] = mapped_column(
        String(32),
        primary_key=True,
        nullable=False,
    )
    value: Mapped[float] = mapped_column(
        Double,
        nullable=False,
    )
    unit: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="e.g. percent, bytes, ms, count",
    )

    __table_args__ = (
        Index("ix_metric_readings_asset_metric_time", "asset_id", "metric_name", "time"),
    )

    def __repr__(self) -> str:
        return (
            f"<MetricReading(asset={self.asset_id}, metric={self.metric_name}, "
            f"value={self.value}, time={self.time})>"
        )


# ---------------------------------------------------------------------------
# MetricAggregate  -- pre-aggregated rollups (hypertable, 7-day chunks)
# ---------------------------------------------------------------------------
class MetricAggregate(Base):
    """Hourly / daily rollup generated via continuous aggregate or batch job."""

    __tablename__ = "metric_aggregates"

    time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        primary_key=True,
        nullable=False,
    )
    asset_id: Mapped[UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    metric_name: Mapped[str] = mapped_column(
        String(32),
        primary_key=True,
        nullable=False,
    )
    avg_value: Mapped[float] = mapped_column(Double, nullable=False)
    min_value: Mapped[float] = mapped_column(Double, nullable=False)
    max_value: Mapped[float] = mapped_column(Double, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        Index("ix_metric_aggregates_asset_metric_time", "asset_id", "metric_name", "time"),
    )

    def __repr__(self) -> str:
        return (
            f"<MetricAggregate(asset={self.asset_id}, metric={self.metric_name}, "
            f"avg={self.avg_value:.2f}, n={self.count}, time={self.time})>"
        )


# ---------------------------------------------------------------------------
# MetricBaseline -- learned normal range per asset and metric (BRD: baseline
# detection). Recomputed from metric_readings over a rolling window.
# ---------------------------------------------------------------------------
class MetricBaseline(Base):
    __tablename__ = "metric_baselines"

    asset_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    metric_name: Mapped[str] = mapped_column(String(32), primary_key=True)
    mean: Mapped[float] = mapped_column(Double, nullable=False)
    stddev: Mapped[float] = mapped_column(Double, nullable=False)
    p95: Mapped[float | None] = mapped_column(Double, nullable=True)
    min_value: Mapped[float] = mapped_column(Double, nullable=False)
    max_value: Mapped[float] = mapped_column(Double, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# ---------------------------------------------------------------------------
# MetricAssetTenant -- which client owns an asset, copied into the metrics
# database so PostgreSQL row-level security can isolate metric rows by
# tenant (the assets table itself lives in baseline_metadata).
# ---------------------------------------------------------------------------
class MetricAssetTenant(Base):
    __tablename__ = "metric_asset_tenants"

    asset_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    client_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
