"""Pydantic v2 schemas for Client, BusinessUnit, and SystemGroup."""

from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class BusinessUnitBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=2000)

class BusinessUnitCreate(BusinessUnitBase):
    pass

class BusinessUnitUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=2000)

class BusinessUnitResponse(BusinessUnitBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    client_id: UUID
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SystemGroupBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    system_type: Optional[str] = Field(None, max_length=64)
    description: Optional[str] = Field(None, max_length=2000)

class SystemGroupCreate(SystemGroupBase):
    business_unit_id: UUID

class SystemGroupUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    system_type: Optional[str] = Field(None, max_length=64)
    description: Optional[str] = Field(None, max_length=2000)

class SystemGroupResponse(SystemGroupBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    business_unit_id: UUID
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


def _retention_days() -> int:
    from services.shared.client_retention import RETENTION_DAYS

    return RETENTION_DAYS


class ClientBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    industry: Optional[str] = Field(None, max_length=128)
    contact_name: Optional[str] = Field(None, max_length=255)
    contact_email: Optional[EmailStr] = None
    contact_phone: Optional[str] = Field(None, max_length=64)
    address: Optional[dict[str, Any]] = None
    is_active: bool = True
    whatsapp_number: Optional[str] = Field(None, pattern=r"^\+[1-9]\d{6,14}$", description="E.164")
    zoho_account_id: Optional[str] = Field(None, max_length=64)
    custom_fields: dict[str, Any] = Field(default_factory=dict)
    tags: List[str] = Field(default_factory=list)
    default_rulebook_id: Optional[UUID] = None
    default_report_template_id: Optional[UUID] = None

class ClientCreate(ClientBase):
    pass

class ClientUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    industry: Optional[str] = Field(None, max_length=128)
    contact_name: Optional[str] = Field(None, max_length=255)
    contact_email: Optional[EmailStr] = None
    contact_phone: Optional[str] = Field(None, max_length=64)
    address: Optional[dict[str, Any]] = None
    is_active: Optional[bool] = None
    whatsapp_number: Optional[str] = Field(None, pattern=r"^\+[1-9]\d{6,14}$", description="E.164")
    zoho_account_id: Optional[str] = Field(None, max_length=64)
    custom_fields: Optional[dict[str, Any]] = None
    tags: Optional[List[str]] = None
    default_rulebook_id: Optional[UUID] = None
    default_report_template_id: Optional[UUID] = None

class ClientResponse(ClientBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    crm_synced_at: Optional[datetime] = None
    deactivated_at: Optional[datetime] = None
    deactivated_by: Optional[UUID] = None
    purge_after: Optional[datetime] = None
    # Days between deactivation and permanent deletion (client data retention).
    retention_days: int = Field(default_factory=lambda: _retention_days())
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

class ClientHierarchyResponse(ClientResponse):
    business_unit_count: int = 0
    system_group_count: int = 0
    asset_count: int = 0

class ClientListResponse(BaseModel):
    items: List[ClientResponse]
    total: int
    page: int
    page_size: int
    pages: int = 0