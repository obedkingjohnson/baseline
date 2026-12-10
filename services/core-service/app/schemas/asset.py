"""Pydantic v2 schemas for Asset domain."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.asset import AssetStatus, SystemTypeEnum


# ---------------------------------------------------------------------------
# Asset schemas
# ---------------------------------------------------------------------------
class AssetBase(BaseModel):
    """Shared Asset fields."""

    hostname: str = Field(..., min_length=1, max_length=255)
    machine_id: Optional[str] = Field(None, max_length=64)
    mac_address: Optional[str] = Field(None, max_length=32)
    ip_address: Optional[str] = Field(None, max_length=255)
    os_version: Optional[str] = Field(None, max_length=255)
    system_type: Optional[SystemTypeEnum] = None
    cpu_cores: Optional[int] = Field(None, ge=1, le=256)
    memory_gb: Optional[int] = Field(None, ge=1, le=4096)
    disk_gb: Optional[int] = Field(None, ge=1)
    health_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    status: AssetStatus = AssetStatus.UNKNOWN
    custom_attributes: Optional[Dict[str, Any]] = None
    vios_partner_id: Optional[UUID] = None
    assessment_inputs: Optional[Dict[str, Any]] = None
    custom_fields: Dict[str, Any] = Field(default_factory=dict)
    tags: List[str] = Field(default_factory=list)
    rulebook_id: Optional[UUID] = None
    system_group_id: Optional[UUID] = None
    tenant_id: Optional[UUID] = None


class AssetCreate(AssetBase):
    """Schema for creating an Asset."""
    pass


class AssetUpdate(BaseModel):
    """Schema for updating an Asset (all fields optional)."""

    hostname: Optional[str] = Field(None, min_length=1, max_length=255)
    machine_id: Optional[str] = Field(None, max_length=64)
    mac_address: Optional[str] = Field(None, max_length=32)
    ip_address: Optional[str] = Field(None, max_length=255)
    os_version: Optional[str] = Field(None, max_length=255)
    system_type: Optional[SystemTypeEnum] = None
    cpu_cores: Optional[int] = Field(None, ge=1, le=256)
    memory_gb: Optional[int] = Field(None, ge=1, le=4096)
    disk_gb: Optional[int] = Field(None, ge=1)
    health_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    status: Optional[AssetStatus] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    vios_partner_id: Optional[UUID] = None
    assessment_inputs: Optional[Dict[str, Any]] = None
    custom_fields: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None
    rulebook_id: Optional[UUID] = None
    system_group_id: Optional[UUID] = None
    tenant_id: Optional[UUID] = None


class AssetResponse(AssetBase):
    """Serialized Asset response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    machine_id: Optional[str] = None
    system_group_id: Optional[UUID] = None
    tenant_id: Optional[UUID] = None
    last_check: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AssetListResponse(BaseModel):
    """Wrapper for paginated asset list."""

    items: List[AssetResponse]
    total: int
    page: int
    page_size: int
    pages: int = 0


# ---------------------------------------------------------------------------
# Filtering & bulk operations
# ---------------------------------------------------------------------------
class AssetListFilters(BaseModel):
    """Query-param filters for GET /assets."""

    client_id: Optional[str] = None
    system_group_id: Optional[str] = None
    status: Optional[AssetStatus] = None
    system_type: Optional[SystemTypeEnum] = None
    os_version: Optional[str] = None
    health_score_min: Optional[float] = Field(None, ge=0.0, le=100.0)
    health_score_max: Optional[float] = Field(None, ge=0.0, le=100.0)
    search: Optional[str] = None

    @field_validator("health_score_max")
    @classmethod
    def max_ge_min(cls, v: Optional[float], info) -> Optional[float]:
        values = info.data
        min_val = values.get("health_score_min")
        if v is not None and min_val is not None and v < min_val:
            raise ValueError("health_score_max must be >= health_score_min")
        return v


class BulkOperationRequest(BaseModel):
    """Request body for bulk asset operations."""

    operation: Literal["update_status", "delete"]
    asset_ids: List[str] = Field(..., min_length=1)
    status: Optional[AssetStatus] = None

    # A field validator does not run when the field is omitted, so the
    # missing-status case slipped through and failed at the database.
    @model_validator(mode="after")
    def status_required_for_update(self) -> "BulkOperationRequest":
        if self.operation == "update_status" and self.status is None:
            raise ValueError("status is required when operation is 'update_status'")
        return self


# ---------------------------------------------------------------------------
# Health response (proxied from analytics-service)
# ---------------------------------------------------------------------------
class AssetHealthResponse(BaseModel):
    """Health score details for a single asset."""

    asset_id: str
    health_score: float
    cpu_health: Optional[float] = None
    memory_health: Optional[float] = None
    disk_health: Optional[float] = None
    network_health: Optional[float] = None
    last_calculated_at: Optional[datetime] = None
    status: Optional[str] = None