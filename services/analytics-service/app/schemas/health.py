"""Pydantic v2 schemas for health scoring, rules, and trends."""

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.health import MetricName


# ============================================================================
# Shared mixins
# ============================================================================
class OrmBase(BaseModel):
    """Base model with ORM mode enabled (Pydantic v2)."""

    model_config = ConfigDict(from_attributes=True)


# ============================================================================
# HealthRule schemas
# ============================================================================
class HealthRuleCreate(BaseModel):
    """Payload to create a new threshold rule."""

    client_id: UUID
    metric_name: MetricName
    warning_threshold: float = Field(..., ge=0.0, description="Warning trigger threshold")
    critical_threshold: float = Field(..., ge=0.0, description="Critical trigger threshold")
    weight: float = Field(default=0.20, ge=0.0, le=1.0, description="Score weight")
    is_active: bool = True


class HealthRuleUpdate(BaseModel):
    """Payload to patch an existing rule (all fields optional)."""

    warning_threshold: float | None = Field(None, ge=0.0)
    critical_threshold: float | None = Field(None, ge=0.0)
    weight: float | None = Field(None, ge=0.0, le=1.0)
    is_active: bool | None = None


class HealthRuleResponse(OrmBase):
    """Serialized HealthRule returned by the API."""

    id: UUID
    client_id: UUID
    metric_name: MetricName
    warning_threshold: float
    critical_threshold: float
    weight: float
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ============================================================================
# Threshold bundle
# ============================================================================
class ThresholdConfig(BaseModel):
    """Per-metric thresholds extracted from a client's rules."""

    metric_name: MetricName
    warning_threshold: float
    critical_threshold: float
    weight: float
    is_active: bool


# ============================================================================
# HealthScore schemas
# ============================================================================
class HealthScoreResponse(OrmBase):
    """Serialized HealthScore snapshot."""

    id: UUID
    asset_id: UUID
    overall_score: float = Field(..., ge=0.0, le=100.0)
    cpu_score: float
    memory_score: float
    disk_score: float
    network_score: float
    services_score: float
    computed_at: datetime


class ScoreDistribution(BaseModel):
    """How scores are distributed across buckets."""

    excellent: int = Field(0, description="Score 90-100")
    good: int = Field(0, description="Score 70-89")
    fair: int = Field(0, description="Score 50-69")
    poor: int = Field(0, description="Score 0-49")


class AggregateScores(BaseModel):
    """Aggregated health statistics for a client or tenant."""

    client_id: UUID
    average_overall: float
    distribution: ScoreDistribution
    total_assets: int
    period_start: datetime
    period_end: datetime


# ============================================================================
# Evaluation & Recalculation
# ============================================================================
class HealthEvaluationRequest(BaseModel):
    """Request body to evaluate raw metric data against active rules."""

    asset_id: UUID
    raw_data: dict[str, float] = Field(
        ...,
        examples=[{"cpu": 45.2, "memory": 78.0, "disk": 62.5, "network": 12.3, "services": 0.0}],
        description="Map of metric_name -> current value",
    )


class HealthRecalculateResponse(BaseModel):
    """Acknowledgement that a recalculation job was queued."""

    message: str
    job_id: str
    queued_at: datetime


# ============================================================================
# Trend analysis
# ============================================================================
class TrendGranularity(str, Enum):
    """Allowed time-bucket widths for trend queries."""

    MINUTE = "1 minute"
    FIVE_MINUTES = "5 minutes"
    FIFTEEN_MINUTES = "15 minutes"
    HOUR = "1 hour"
    DAY = "1 day"


class HealthTrendRequest(BaseModel):
    """Query parameters for trend endpoint (also usable as form data)."""

    asset_id: UUID
    metric: MetricName
    start: datetime
    end: datetime
    granularity: TrendGranularity = TrendGranularity.HOUR


class TrendDatapoint(BaseModel):
    """Single bucket in a trend series."""

    bucket: datetime
    avg_value: float
    min_value: float
    max_value: float
    sample_count: int


class HealthTrendResponse(BaseModel):
    """Full trend series for an asset + metric combination."""

    asset_id: UUID
    metric: MetricName
    granularity: str
    datapoints: list[TrendDatapoint]
    total_samples: int


# ============================================================================
# Score comparison / delta
# ============================================================================
class ScoreDelta(BaseModel):
    """Change in a score component between two evaluations."""

    component: MetricName
    previous: float
    current: float
    delta: float


class HealthEvaluationResponse(BaseModel):
    """Result of an on-demand evaluation including the computed score."""

    asset_id: UUID
    overall_score: float
    component_scores: dict[str, float]
    state: str = Field(..., pattern="^(healthy|warning|critical)$")
    triggered_rules: list[str]
    computed_at: datetime
