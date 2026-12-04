"""
Alert Service SQLAlchemy Models

Alert  -  the central alert entity with full lifecycle tracking.
AlertPolicy  -  per-client routing and escalation rules.
AlertTimeline  -  immutable audit log of every alert action.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import List, Optional

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.shared.models.base import Base, UUIDMixin, TimestampMixin


# ── Enums ────────────────────────────────────────────────────────────

class Severity(PyEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFORMATIONAL = "informational"


class AlertStatus(PyEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    SUPERSEDED = "superseded"


class TimelineAction(PyEnum):
    CREATED = "created"
    ACKNOWLEDGED = "acknowledged"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    SUPERSEDED = "superseded"
    NOTIFIED = "notified"


# ── Alert ─────────────────────────────────────────────────────────────

class Alert(Base, UUIDMixin, TimestampMixin):
    """A monitored-condition alert with full lifecycle tracking."""

    __tablename__ = "alerts"
    __table_args__ = (
        sa.Index("ix_alerts_client_status", "client_id", "status"),
        sa.Index("ix_alerts_severity_created", "severity", "created_at"),
        sa.Index("ix_alerts_asset", "asset_id"),
    )

    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    # values_callable=[e.value for e in x] (lowercase), NOT [e.name for
    # e in x] (uppercase). This was the actual missing piece: the WRITE
    # path (via asyncpg's native enum handling) empirically always sends
    # .value regardless of values_callable, while the READ path follows
    # whatever values_callable declares  -  with NO values_callable, reads
    # default to matching by .name (uppercase), which broke the moment
    # the DB's own enum labels were changed to lowercase to match the
    # write side. Explicitly using .value here aligns both directions:
    # write already produces lowercase (confirmed empirically many times
    # over), and now read expects lowercase too, matching the DB's
    # actual current labels (critical/warning/healthy).
    severity: Mapped[Severity] = mapped_column(
        sa.Enum(Severity, name="severity_enum", native_enum=True, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=Severity.WARNING,
    )
    title: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(sa.Text, nullable=True)
    # AlertStatus untouched  -  confirmed working throughout this whole
    # investigation with uppercase DB labels + values_callable=.name.
    status: Mapped[AlertStatus] = mapped_column(
        sa.Enum(AlertStatus, name="alert_status_enum", native_enum=True, values_callable=lambda x: [e.name for e in x]),
        nullable=False,
        default=AlertStatus.OPEN,
    )
    acknowledged_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
    )
    escalation_count: Mapped[int] = mapped_column(
        sa.Integer,
        nullable=False,
        default=0,
    )

    # Provenance: every analytics-generated alert can be traced back to the
    # exact uploaded output file / analysis and metric that produced it.
    # These are deliberately not FKs: upload-service owns those tables.
    source_upload_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    source_analysis_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    source_filename: Mapped[Optional[str]] = mapped_column(sa.String(255), nullable=True)
    category_key: Mapped[Optional[str]] = mapped_column(sa.String(100), nullable=True, index=True)
    metric_key: Mapped[Optional[str]] = mapped_column(sa.String(140), nullable=True, index=True)
    metric_value: Mapped[Optional[float]] = mapped_column(sa.Float, nullable=True)
    metric_unit: Mapped[Optional[str]] = mapped_column(sa.String(40), nullable=True)
    metric_score: Mapped[Optional[float]] = mapped_column(sa.Float, nullable=True)
    threshold_warning: Mapped[Optional[float]] = mapped_column(sa.Float, nullable=True)
    threshold_critical: Mapped[Optional[float]] = mapped_column(sa.Float, nullable=True)
    threshold_direction: Mapped[Optional[str]] = mapped_column(sa.String(16), nullable=True)
    resource_key: Mapped[Optional[str]] = mapped_column(sa.String(255), nullable=True)
    # Set when a newer generated file, or a re-evaluation of this same file,
    # replaced the alert. Equal to source_upload_id when this file's own
    # later evaluation cleared the breach, so deleting a different file
    # does not reopen it.
    superseded_by_upload_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)

    timeline: Mapped[List["AlertTimeline"]] = relationship(
        "AlertTimeline",
        back_populates="alert",
        cascade="all, delete-orphan",
        order_by="AlertTimeline.created_at",
    )


# ── AlertPolicy ───────────────────────────────────────────────────────

class AlertPolicy(Base, UUIDMixin, TimestampMixin):
    """Per-client escalation and notification routing policy."""

    __tablename__ = "alert_policies"
    __table_args__ = (
        sa.Index("ix_alert_policies_client", "client_id"),
    )

    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    # Same fix as Alert.severity above  -  .value (lowercase), matching
    # this enum type's DB labels, also renamed to lowercase.
    severity_filter: Mapped[Severity] = mapped_column(
        sa.Enum(Severity, name="policy_severity_enum", native_enum=True, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=Severity.WARNING,
    )
    escalation_delay_minutes: Mapped[int] = mapped_column(
        sa.Integer,
        nullable=False,
        default=15,
    )
    notify_channels: Mapped[List[str]] = mapped_column(
        ARRAY(sa.String(20)),
        nullable=False,
        default=list,
    )
    webhook_url: Mapped[Optional[str]] = mapped_column(
        sa.String(512),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        default=True,
    )


# ── AlertTimeline ─────────────────────────────────────────────────────

class AlertTimeline(Base, UUIDMixin):
    """Immutable audit log entry for every alert action."""

    __tablename__ = "alert_timeline"
    __table_args__ = (
        sa.Index("ix_alert_timeline_alert", "alert_id"),
        sa.Index("ix_alert_timeline_created", "created_at"),
    )

    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("alerts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # TimelineAction untouched  -  single-use (like AlertStatus), confirmed
    # not to share Severity's problem, DB labels stayed uppercase.
    action: Mapped[TimelineAction] = mapped_column(
        sa.Enum(TimelineAction, name="timeline_action_enum", native_enum=True, values_callable=lambda x: [e.name for e in x]),
        nullable=False,
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    details: Mapped[Optional[str]] = mapped_column(sa.Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    alert: Mapped["Alert"] = relationship("Alert", back_populates="timeline")