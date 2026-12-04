"""Pydantic schemas for audit log endpoints."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AuditQueryParams(BaseModel):
    """Query parameters for filtering audit logs."""

    user_id: UUID | None = Field(None, description="Filter by user UUID")
    user_email: str | None = Field(None, description="Filter by user email")
    action: str | None = Field(None, description="Filter by action type (login, logout, create, etc.)")
    resource_type: str | None = Field(None, description="Filter by resource type")
    tenant_id: UUID | None = Field(None, description="Filter by tenant UUID")
    start_date: datetime | None = Field(None, description="Start of date range (ISO 8601)")
    end_date: datetime | None = Field(None, description="End of date range (ISO 8601)")
    page: int = Field(default=1, ge=1, description="Page number")
    page_size: int = Field(default=20, ge=1, le=500, description="Items per page")


class AuditResponse(BaseModel):
    """Single audit log entry response."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Audit log entry ID")
    user_id: UUID | None = Field(None, description="User UUID")
    user_email: str | None = Field(None, description="User email at time of action")
    action: str = Field(..., description="Action performed")
    resource_type: str | None = Field(None, description="Type of resource affected")
    resource_id: str | None = Field(None, description="Resource identifier")
    tenant_id: UUID | None = Field(None, description="Tenant UUID")
    details: dict | None = Field(None, description="Additional JSON details")
    ip_address: str | None = Field(None, description="Client IP address")
    user_agent: str | None = Field(None, description="Client user agent string")
    created_at: datetime = Field(..., description="Timestamp of the action")


class AuditExportRequest(BaseModel):
    """Request body for exporting audit logs."""

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "format": "csv",
            "start_date": "2024-01-01T00:00:00Z",
            "end_date": "2024-12-31T23:59:59Z",
            "tenant_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
        }
    })

    format: str = Field(default="csv", pattern=r"^(csv|json)$", description="Export format: csv or json")
    start_date: datetime | None = Field(None, description="Start of export range")
    end_date: datetime | None = Field(None, description="End of export range")
    tenant_id: UUID | None = Field(None, description="Filter by tenant")
    user_id: UUID | None = Field(None, description="Filter by user")
    action: str | None = Field(None, description="Filter by action type")
