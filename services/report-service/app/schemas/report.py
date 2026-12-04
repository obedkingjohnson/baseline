"""Pydantic v2 schemas for report-service."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, Union
from uuid import UUID

from pydantic import field_validator, BaseModel, Field, ConfigDict

from app.models.report import ReportTemplateType, ReportStatus, ScheduleFrequency


# ---------------------------------------------------------------------------
# Report Template
# ---------------------------------------------------------------------------

class ReportTemplateResponse(BaseModel):
    """Public view of a report template."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: ReportTemplateType
    description: Optional[str] = None
    parameters_schema: Dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

class ReportCreateRequest(BaseModel):
    """Request body to create a new report generation job."""

    client_id: UUID
    template_id: UUID
    parameters: Dict[str, Any] = Field(default_factory=dict)


class GenerateReportRequest(ReportCreateRequest):
    """Inline (synchronous) report generation request."""

    generated_by: Optional[UUID] = None


class ReportResponse(BaseModel):
    """Public view of a generated report record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: UUID
    template_id: UUID
    template_name: Optional[ReportTemplateType] = None
    parameters: Dict[str, Any] = Field(default_factory=dict)
    status: ReportStatus
    minio_path: Optional[str] = None
    file_size: Optional[int] = None
    generated_by: Optional[UUID] = None
    generated_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    schedule_id: Optional[UUID] = None
    delivery_status: Optional[str] = None
    delivery_error: Optional[str] = None
    delivered_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ReportListFilters(BaseModel):
    """Query filters for the report list endpoint."""

    client_id: Optional[UUID] = None
    template_id: Optional[UUID] = None
    status: Optional[ReportStatus] = None
    generated_by: Optional[UUID] = None


# ---------------------------------------------------------------------------
# Report Schedule
# ---------------------------------------------------------------------------

class ReportScheduleCreate(BaseModel):
    """Request body to create a scheduled report."""

    client_id: UUID
    template_id: UUID
    name: str = Field(..., min_length=1, max_length=255)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    frequency: ScheduleFrequency
    recipients: List[str] = Field(default_factory=list)
    next_run_at: Optional[datetime] = None
    is_active: bool = True

    @field_validator("recipients")
    @classmethod
    def _valid_recipients(cls, v):
        from services.shared.mailer import valid_address
        if v is None:
            return v
        cleaned = [a.strip() for a in v if a and a.strip()]
        bad = [a for a in cleaned if not valid_address(a)]
        if bad:
            raise ValueError("recipients must be valid e-mail addresses")
        return cleaned


class ReportScheduleUpdate(BaseModel):
    """Request body to update an existing schedule."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    parameters: Optional[Dict[str, Any]] = None
    frequency: Optional[ScheduleFrequency] = None
    recipients: Optional[List[str]] = None
    next_run_at: Optional[datetime] = None
    is_active: Optional[bool] = None
    template_id: Optional[UUID] = None

    @field_validator("recipients")
    @classmethod
    def _valid_recipients(cls, v):
        from services.shared.mailer import valid_address
        if v is None:
            return v
        cleaned = [a.strip() for a in v if a and a.strip()]
        bad = [a for a in cleaned if not valid_address(a)]
        if bad:
            raise ValueError("recipients must be valid e-mail addresses")
        return cleaned


class ReportScheduleResponse(BaseModel):
    """Public view of a report schedule."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: UUID
    template_id: UUID
    template_name: Optional[ReportTemplateType] = None
    name: str
    parameters: Dict[str, Any] = Field(default_factory=dict)
    frequency: ScheduleFrequency
    recipients: List[str] = Field(default_factory=list)
    next_run_at: Optional[datetime] = None
    is_active: bool
    last_run_at: Optional[datetime] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Scheduled run (internal / celery)
# ---------------------------------------------------------------------------

class ScheduledReportRun(BaseModel):
    """Lightweight DTO used by the scheduler to queue a scheduled report."""

    schedule_id: UUID
    client_id: UUID
    template_id: UUID
    name: str
    parameters: Dict[str, Any]
    recipients: List[str]


TableCell = Optional[Union[str, int, float, bool]]


class TableSummaryItem(BaseModel):
    label: str = Field(..., min_length=1, max_length=60)
    value: Union[str, int, float] = Field(...)

    @field_validator("value")
    @classmethod
    def _short(cls, v):
        if isinstance(v, str) and len(v) > 60:
            raise ValueError("summary value too long")
        return v


class TableExportRequest(BaseModel):
    """A page export rendered as a PDF: the same columns and rows the page
    exports as CSV (Health Analytics, Alerts, Audit Logs)."""
    kind: Literal["analytics", "alerts", "audit"]
    columns: List[str] = Field(..., min_length=1, max_length=30)
    rows: List[List[TableCell]] = Field(default_factory=list, max_length=5000)
    summary: List[TableSummaryItem] = Field(default_factory=list, max_length=6)
    scope: Optional[str] = Field(None, max_length=200, description="Client filter shown in the header (platform admins)")
    filters: Optional[str] = Field(None, max_length=500, description="Human-readable filters shown in the header")

    @field_validator("columns")
    @classmethod
    def _columns(cls, v):
        if any(not str(c).strip() or len(str(c)) > 60 for c in v):
            raise ValueError("column names must be 1 to 60 characters")
        return v

    @field_validator("rows")
    @classmethod
    def _rows(cls, v, info):
        width = len(info.data.get("columns") or [])
        for row in v:
            if width and len(row) != width:
                raise ValueError("every row must have one cell per column")
            if any(isinstance(c, str) and len(c) > 2000 for c in row):
                raise ValueError("cell too long")
        return v

