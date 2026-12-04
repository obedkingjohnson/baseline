"""Pydantic v2 schemas for settings / profile / organisation endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

class ProfileUpdate(BaseModel):
    """Request body for updating a user's profile."""

    full_name: Optional[str] = Field(None, max_length=255, description="Full display name")
    phone: Optional[str] = Field(None, max_length=20, description="Phone number in international format")
    job_title: Optional[str] = Field(None, max_length=100, description="User job title")


class ProfileResponse(BaseModel):
    """Full profile response (merged from auth-service)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    email: Optional[str] = None
    full_name: Optional[str] = None
    phone: Optional[str] = None
    job_title: Optional[str] = None
    role: Optional[str] = None
    mfa_enabled: bool = False
    timezone: str = "Africa/Lagos"
    language: str = "en"
    created_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Organisation settings
# ---------------------------------------------------------------------------

class OrganizationUpdate(BaseModel):
    """Organisation details. Every field is optional; omitted fields are
    left unchanged. Retention now lives in the platform retention policy
    (auth-service, Settings > Security)."""

    name: Optional[str] = Field(None, max_length=255)
    industry: Optional[str] = Field(None, max_length=128)
    website: Optional[str] = Field(None, max_length=255)
    country: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=2000)
    contact_name: Optional[str] = Field(None, max_length=255)
    contact_email: Optional[EmailStr] = None
    contact_phone: Optional[str] = Field(None, max_length=32)
    support_email: Optional[EmailStr] = None
    address: Optional[Dict[str, Any]] = Field(None, description="street, city, state, zip, country")


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str = ""
    industry: Optional[str] = ""
    website: Optional[str] = ""
    country: Optional[str] = ""
    description: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    support_email: Optional[str] = None
    address: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Notification preferences
# ---------------------------------------------------------------------------

class NotificationSettings(BaseModel):
    """Flat notification preferences stored in Redis."""

    model_config = ConfigDict(from_attributes=True)

    in_platform_enabled: bool = Field(True, description="In-platform notifications enabled")
    email_enabled: bool = Field(True, description="Email notifications enabled")
    webhook_enabled: bool = Field(False, description="Webhook notifications enabled")
    email_frequency: str = Field("immediate", description="Email digest frequency: immediate, hourly, daily, weekly")
    alert_notifications: bool = Field(True, description="Alert notifications enabled")
    health_summaries: bool = Field(True, description="Health check summary notifications")
    report_availability: bool = Field(True, description="Report ready notifications")
    maintenance_windows: bool = Field(False, description="Maintenance window notifications")
    webhook_url: Optional[str] = Field(None, description="Webhook endpoint URL")

# ---------------------------------------------------------------------------
# Metric threshold configuration
# ---------------------------------------------------------------------------

class MetricThreshold(BaseModel):
    """Threshold for one normalized metric."""
    metric_name: str = Field(..., min_length=1, max_length=160)
    label: Optional[str] = Field(None, max_length=255)
    warning_threshold: float
    critical_threshold: float
    low_threshold: Optional[float] = None
    unit: Optional[str] = Field(None, max_length=32)
    direction: str = Field(default="above", pattern="^(above|below)$")
    enabled: bool = True
    origin: Optional[str] = None


class CategoryThresholds(BaseModel):
    category: str = Field(..., min_length=1, max_length=96)
    metrics: list[MetricThreshold] = Field(default_factory=list)


class ThresholdBundle(BaseModel):
    system_type: str = Field(..., min_length=1, max_length=64)
    # Overall health score is a minimum-score rule: below warning is warning,
    # below critical is critical. Defaults match the metric score bands
    # (healthy from 70, warning from 40, critical below 40).
    overall_warning_score: float = 70
    overall_critical_score: float = 40
    overall_low_score: float = 85
    categories: list[CategoryThresholds] = Field(default_factory=list)


class EffectiveThresholdBundle(ThresholdBundle):
    asset_id: Optional[str] = None
    source: str = "system_default"
    default_categories: list[CategoryThresholds] = Field(default_factory=list)
    override_categories: list[CategoryThresholds] = Field(default_factory=list)
