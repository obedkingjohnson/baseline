"""Maintenance windows (FR-A-003) and on-call rotations (FR-A-002)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from services.shared.models.base import Base, TimestampMixin, UUIDMixin


class MaintenanceWindow(Base, UUIDMixin, TimestampMixin):
    """While a window is active, alerts for the client (or one asset) are
    still recorded but no notifications are sent and nothing auto-escalates."""

    __tablename__ = "maintenance_windows"
    __table_args__ = (
        sa.CheckConstraint("ends_at > starts_at", name="ck_maintenance_window_order"),
        sa.Index("ix_maintenance_client_period", "client_id", "starts_at", "ends_at"),
    )

    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    asset_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(sa.Text, nullable=True)
    starts_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)


class OnCallSchedule(Base, UUIDMixin, TimestampMixin):
    """A rotation of people. ``members`` is an ordered list of
    {"name", "email", "phone"}; the shift changes every ``rotation_hours``
    counted from ``starts_at``. The next person in the list is the backup."""

    __tablename__ = "oncall_schedules"

    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    members: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    rotation_hours: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=168)
    starts_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=True)
