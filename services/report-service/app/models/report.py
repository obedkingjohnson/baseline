"""Report service SQLAlchemy models."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from services.shared.models.base import Base, UUIDMixin, TimestampMixin


class ReportTemplateType(str, enum.Enum):
    executive = "executive"
    compliance = "compliance"
    capacity = "capacity"
    incident = "incident"
    custom = "custom"


class ReportStatus(str, enum.Enum):
    pending = "pending"
    generating = "generating"
    completed = "completed"
    failed = "failed"


class ScheduleFrequency(str, enum.Enum):
    once = "once"
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"


class ReportTemplate(Base, UUIDMixin):
    """Pre-defined report templates with JSON schema for parameters."""

    __tablename__ = "report_templates"

    name: Mapped[ReportTemplateType] = mapped_column(
        Enum(ReportTemplateType, name="reporttemplatetype"),
        nullable=False,
        unique=True,
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    parameters_schema: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    reports: Mapped[List["Report"]] = relationship(
        back_populates="template", lazy="selectin"
    )
    schedules: Mapped[List["ReportSchedule"]] = relationship(
        back_populates="template", lazy="selectin"
    )


class Report(Base, UUIDMixin, TimestampMixin):
    """Individual report generated from a template."""

    __tablename__ = "reports"

    client_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("report_templates.id", ondelete="CASCADE"),
        nullable=False,
    )
    parameters: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        Enum(ReportStatus, name="reportstatus"),
        default=ReportStatus.pending,
        nullable=False,
        index=True,
    )
    minio_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    file_size: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    generated_by: Mapped[Optional[uuid.UUID]] = mapped_column(nullable=True)
    generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Scheduled delivery (BRD: scheduled reports are e-mailed to recipients).
    schedule_id: Mapped[Optional[uuid.UUID]] = mapped_column(nullable=True, index=True)
    delivery_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    delivery_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    template: Mapped[ReportTemplate] = relationship(back_populates="reports")


class ReportSchedule(Base, UUIDMixin):
    """Scheduled recurring report generation."""

    __tablename__ = "report_schedules"

    client_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("report_templates.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    parameters: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    frequency: Mapped[ScheduleFrequency] = mapped_column(
        Enum(ScheduleFrequency, name="schedulefrequency"),
        nullable=False,
    )
    recipients: Mapped[List[str]] = mapped_column(ARRAY(Text), default=list, nullable=False)
    next_run_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    last_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )

    template: Mapped[ReportTemplate] = relationship(back_populates="schedules")


class ReportLayout(Base, UUIDMixin, TimestampMixin):
    """A custom report designed in the drag-and-drop builder."""

    __tablename__ = "report_layouts"

    client_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    blocks: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(nullable=True)
