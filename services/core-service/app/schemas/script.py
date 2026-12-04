"""Pydantic v2 schemas for Script domain."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Script schemas
# ---------------------------------------------------------------------------
class ScriptBase(BaseModel):
    """Shared Script fields."""

    name: str = Field(..., min_length=1, max_length=255)
    version: str = Field(default="1.0.0", max_length=32)
    system_type: Optional[str] = Field(None, max_length=64)
    # Target OS/platform version (e.g. "RHEL 8"), sourced from the managed
    # Systems page  -  distinct from `version` above, which is the script's
    # own semver.
    system_version: Optional[str] = Field(None, max_length=128)
    description: Optional[str] = Field(None, max_length=2000)
    is_active: bool = True


class ScriptCreate(ScriptBase):
    """Schema for creating a Script record (metadata only)."""
    client_id: Optional[str] = None
    minio_path: str = ""
    checksum: Optional[str] = None


class ScriptUpdate(BaseModel):
    """Schema for updating a Script (all fields optional)."""

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    version: Optional[str] = Field(None, max_length=32)
    system_type: Optional[str] = Field(None, max_length=64)
    system_version: Optional[str] = Field(None, max_length=128)
    description: Optional[str] = Field(None, max_length=2000)
    is_active: Optional[bool] = None


class ScriptResponse(ScriptBase):
    """Serialized Script response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: Optional[UUID] = None
    minio_path: str
    checksum: Optional[str] = None
    uploaded_by: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ScriptListResponse(BaseModel):
    """Wrapper for paginated script list."""

    items: List[ScriptResponse]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------------------
# Script version history
# ---------------------------------------------------------------------------
class ScriptVersionResponse(BaseModel):
    """Represents a historical version of a script."""

    id: str
    script_id: str
    version: str
    minio_path: str
    checksum: Optional[str] = None
    created_by: Optional[str] = None
    created_at: Optional[datetime] = None