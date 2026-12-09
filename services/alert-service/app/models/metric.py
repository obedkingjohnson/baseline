"""Metric alert rules, firing state and silences."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from services.shared.models.base import Base, TimestampMixin, UUIDMixin


class MetricAlertRule(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "metric_alert_rules"

    name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    enabled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    scope: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    client_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    asset_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    metric: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    series_key: Mapped[str] = mapped_column(sa.String(160), nullable=False, default="", server_default="")
    operator: Mapped[str] = mapped_column(sa.String(8), nullable=False, default="gt", server_default="gt")
    threshold: Mapped[Optional[float]] = mapped_column(sa.Float, nullable=True)
    duration_seconds: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    severity: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    channels: Mapped[list] = mapped_column(ARRAY(sa.String(20)), nullable=False, server_default="{}")
    teams_webhook_url: Mapped[Optional[str]] = mapped_column(sa.String(512), nullable=True)
    slack_webhook_url: Mapped[Optional[str]] = mapped_column(sa.String(512), nullable=True)
    webhook_url: Mapped[Optional[str]] = mapped_column(sa.String(512), nullable=True)


class MetricAlertState(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "metric_alert_states"
    __table_args__ = (
        sa.Index("ix_metric_alert_states_open", "rule_id", "asset_id", "series_key", "state"),
    )

    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("metric_alert_rules.id", ondelete="CASCADE"), nullable=False,
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    series_key: Mapped[str] = mapped_column(sa.String(160), nullable=False, default="", server_default="")
    state: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    alert_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    last_value: Mapped[Optional[float]] = mapped_column(sa.Float, nullable=True)
    fired_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    acked_at: Mapped[Optional[datetime]] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    acked_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    hostname: Mapped[Optional[str]] = mapped_column(sa.String(255), nullable=True)


class MetricSilence(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "metric_silences"

    rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    client_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    asset_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    starts_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(sa.Text, nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
