"""Domain models for the metadata DB (rules & scores)."""

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    DateTime,
    Float,
    Boolean,
    Enum as SAEnum,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from services.shared.models.base import Base, UUIDMixin, TimestampMixin


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------
class MetricName(str, enum.Enum):
    """Supported metric dimensions for health scoring."""

    CPU = "cpu"
    MEMORY = "memory"
    DISK = "disk"
    NETWORK = "network"
    SERVICES = "services"


# ---------------------------------------------------------------------------
# HealthRule
# ---------------------------------------------------------------------------
class HealthRule(Base, UUIDMixin, TimestampMixin):
    """Threshold rule configured per client for a given metric dimension."""

    __tablename__ = "health_rules"

    # No FK to clients.id  -  that table lives in core-service's database
    # domain, not this service's. A hard cross-service FK constraint
    # here made table creation fail outright (SQLAlchemy can't resolve
    # a referenced table it has no model for) the moment anything tried
    # to write a row  -  same issue already fixed on Alert.asset_id in
    # alert-service earlier.
    client_id: Mapped[UUID] = mapped_column(
        nullable=False,
        index=True,
    )
    metric_name: Mapped[MetricName] = mapped_column(
        SAEnum(MetricName, name="metric_name_enum"),
        nullable=False,
    )
    warning_threshold: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        comment="Value at or above which triggers a WARNING state",
    )
    critical_threshold: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        comment="Value at or above which triggers a CRITICAL state",
    )
    weight: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.20,
        comment="Relative weight in the overall score (0.0-1.0)",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    __table_args__ = (
        # One rule per (client, metric) pair
        {"sqlite_autoincrement": True},
    )

    def __repr__(self) -> str:
        return (
            f"<HealthRule(id={self.id}, client={self.client_id}, "
            f"metric={self.metric_name.value}, warning={self.warning_threshold}, "
            f"critical={self.critical_threshold}, weight={self.weight})>"
        )


# ---------------------------------------------------------------------------
# HealthScore
# ---------------------------------------------------------------------------
class HealthScore(Base, UUIDMixin):
    """Snapshot of computed health scores for an asset."""

    __tablename__ = "health_scores"

    # No FK to assets.id  -  same reasoning as HealthRule.client_id above.
    asset_id: Mapped[UUID] = mapped_column(
        nullable=False,
        index=True,
    )
    overall_score: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        comment="Weighted aggregate score (0-100)",
    )
    cpu_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    memory_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    disk_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    network_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    services_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    def __repr__(self) -> str:
        return (
            f"<HealthScore(asset={self.asset_id}, overall={self.overall_score:.1f}, "
            f"computed_at={self.computed_at})>"
        )