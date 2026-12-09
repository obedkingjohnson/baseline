"""
Alert Service Pydantic Schemas

Request/response models for alert lifecycle, policies, notifications.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ── Enums ────────────────────────────────────────────────────────────

class Severity(str, Enum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFORMATIONAL = "informational"


class AlertStatus(str, Enum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    SUPERSEDED = "superseded"


class TimelineAction(str, Enum):
    CREATED = "created"
    ACKNOWLEDGED = "acknowledged"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    SUPERSEDED = "superseded"
    NOTIFIED = "notified"


class NotificationChannel(str, Enum):
    EMAIL = "email"
    WHATSAPP = "whatsapp"
    SMS = "sms"
    WEBHOOK = "webhook"
    IN_APP = "in_app"
    TEAMS = "teams"
    SLACK = "slack"


# ── Timeline Schemas ─────────────────────────────────────────────────

class TimelineEntryResponse(BaseModel):
    """Single timeline entry."""
    model_config = ConfigDict(from_attributes=True, use_enum_values=True)

    id: uuid.UUID
    alert_id: uuid.UUID
    action: TimelineAction
    user_id: Optional[uuid.UUID] = None
    details: Optional[str] = None
    created_at: datetime


# ── Alert Schemas ────────────────────────────────────────────────────

class AlertCreate(BaseModel):
    """Create a new alert, optionally linked to the analysis evidence that produced it."""
    asset_id: uuid.UUID
    client_id: uuid.UUID
    severity: Severity
    title: str = Field(..., max_length=255)
    description: Optional[str] = None
    source_upload_id: Optional[uuid.UUID] = None
    source_analysis_id: Optional[uuid.UUID] = None
    source_filename: Optional[str] = Field(default=None, max_length=255)
    category_key: Optional[str] = Field(default=None, max_length=100)
    metric_key: Optional[str] = Field(default=None, max_length=140)
    metric_value: Optional[float] = None
    metric_unit: Optional[str] = Field(default=None, max_length=40)
    metric_score: Optional[float] = None
    threshold_warning: Optional[float] = None
    threshold_critical: Optional[float] = None
    threshold_direction: Optional[str] = Field(default=None, max_length=16)
    resource_key: Optional[str] = Field(default=None, max_length=255)


class AlertUpdate(BaseModel):
    """Update an existing alert."""
    severity: Optional[Severity] = None
    title: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = None


class AlertResponse(BaseModel):
    """Full alert response with timeline."""
    model_config = ConfigDict(from_attributes=True, use_enum_values=True)

    id: uuid.UUID
    asset_id: uuid.UUID
    client_id: uuid.UUID
    severity: Severity
    title: str
    description: Optional[str] = None
    status: AlertStatus
    acknowledged_by: Optional[uuid.UUID] = None
    resolved_at: Optional[datetime] = None
    escalation_count: int
    source_upload_id: Optional[uuid.UUID] = None
    source_analysis_id: Optional[uuid.UUID] = None
    source_filename: Optional[str] = None
    category_key: Optional[str] = None
    metric_key: Optional[str] = None
    metric_value: Optional[float] = None
    metric_unit: Optional[str] = None
    metric_score: Optional[float] = None
    threshold_warning: Optional[float] = None
    threshold_critical: Optional[float] = None
    threshold_direction: Optional[str] = None
    resource_key: Optional[str] = None
    superseded_by_upload_id: Optional[uuid.UUID] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    timeline: List[TimelineEntryResponse] = []


class LatestFinding(BaseModel):
    """One current breach from the latest generated output file."""
    severity: str
    title: str = Field(..., max_length=255)
    description: Optional[str] = None
    category_key: Optional[str] = Field(default=None, max_length=100)
    metric_key: Optional[str] = Field(default=None, max_length=140)
    resource_key: Optional[str] = Field(default=None, max_length=255)
    metric_value: Optional[float] = None
    metric_unit: Optional[str] = Field(default=None, max_length=40)
    metric_score: Optional[float] = None
    threshold_warning: Optional[float] = None
    threshold_critical: Optional[float] = None
    threshold_direction: Optional[str] = Field(default=None, max_length=16)


class ApplyLatestAlerts(BaseModel):
    """Replace the asset's open alerts with the latest generated file's breaches."""
    asset_id: uuid.UUID
    client_id: Optional[uuid.UUID] = None
    upload_id: uuid.UUID
    analysis_id: Optional[uuid.UUID] = None
    source_filename: Optional[str] = Field(default=None, max_length=255)
    is_latest: bool = True
    findings: List[LatestFinding] = []


class PromoteLatestAlerts(BaseModel):
    """After a file is deleted, make the new latest generated file's alerts current."""
    asset_id: uuid.UUID
    keep_upload_id: Optional[uuid.UUID] = None


class AlertFilterParams(BaseModel):
    """Query parameters for alert list filtering."""
    severity: Optional[Severity] = None
    status: Optional[AlertStatus] = None
    client_id: Optional[uuid.UUID] = None
    asset_id: Optional[uuid.UUID] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=500)


class AlertActionRequest(BaseModel):
    """Acknowledge, escalate, or resolve an alert."""
    user_id: Optional[uuid.UUID] = None
    note: Optional[str] = None


# ── Policy Schemas ───────────────────────────────────────────────────

class AlertPolicyCreate(BaseModel):
    """Create or update an alert policy."""
    client_id: uuid.UUID
    name: str = Field(..., max_length=120)
    severity_filter: Severity
    escalation_delay_minutes: int = Field(default=15, ge=1, le=1440)
    notify_channels: List[NotificationChannel]
    webhook_url: Optional[str] = None
    is_active: bool = True


class AlertPolicyUpdate(BaseModel):
    """Partial update for an alert policy."""
    name: Optional[str] = Field(default=None, max_length=120)
    severity_filter: Optional[Severity] = None
    escalation_delay_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    notify_channels: Optional[List[NotificationChannel]] = None
    webhook_url: Optional[str] = None
    is_active: Optional[bool] = None


class AlertPolicyResponse(BaseModel):
    """Alert policy response."""
    model_config = ConfigDict(from_attributes=True, use_enum_values=True)

    id: uuid.UUID
    client_id: uuid.UUID
    name: str
    severity_filter: Severity
    escalation_delay_minutes: int
    notify_channels: List[NotificationChannel]
    webhook_url: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None


# ── Escalation / Notification Schemas ────────────────────────────────

class EscalationResult(BaseModel):
    """Result of an escalation attempt."""
    alert_id: uuid.UUID
    previous_status: AlertStatus
    new_status: AlertStatus
    policies_matched: int
    channels_dispatched: List[NotificationChannel]
    notifications_sent: int
    errors: List[str] = []


class NotificationPayload(BaseModel):
    """Payload for a single notification dispatch."""
    channel: NotificationChannel
    recipient: str
    subject: str
    body_text: str
    body_html: Optional[str] = None
