"""Pydantic schemas for user management endpoints."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field
from app.models.user import RoleEnum




# ---------------------------------------------------------------------------
# User Create / Update
# ---------------------------------------------------------------------------

class UserCreate(BaseModel):
    """Schema for creating a new user."""

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "email": "operator@client1.com",
            "password": "SecurePass123!",
            "full_name": "Jane Operator",
            "role": "OPERATOR",
            "client_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
        }
    })

    email: EmailStr = Field(..., description="Unique email address")
    password: str = Field(..., min_length=8, max_length=256, description="Initial password (must meet the password policy)")
    full_name: str | None = Field(None, max_length=255, description="Full display name")
    phone: str | None = Field(None, max_length=20, description="Phone number in international format")
    job_title: str | None = Field(None, max_length=100, description="User job title")
    role: RoleEnum = Field(default=RoleEnum.READ_ONLY, description="RBAC role")
    client_id: UUID | None = Field(None, description="Associated client/tenant UUID")


class UserUpdate(BaseModel):
    """Schema for updating an existing user."""

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "full_name": "Jane Updated",
            "role": "CLIENT_ADMIN",
            "is_active": True,
        }
    })

    full_name: str | None = Field(None, max_length=255, description="Full display name")
    phone: str | None = Field(None, max_length=20, description="Phone number in international format")
    job_title: str | None = Field(None, max_length=100, description="User job title")
    role: RoleEnum | None = Field(None, description="RBAC role")
    client_id: UUID | None = Field(None, description="Associated client/tenant UUID")
    is_active: bool | None = Field(None, description="Activate or deactivate the user")


# ---------------------------------------------------------------------------
# User Response
# ---------------------------------------------------------------------------

class UserResponse(BaseModel):
    """Full user response schema."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="User UUID")
    # Output only: stored addresses are not re-validated, so GDPR-erased
    # placeholders (erased-...@erased.invalid) can still be listed.
    email: str = Field(..., description="Email address")
    full_name: str | None = Field(None, description="Full display name")
    phone: str | None = Field(None, description="Phone number")
    job_title: str | None = Field(None, description="User job title")
    role: RoleEnum = Field(..., description="RBAC role")
    client_id: UUID | None = Field(None, description="Associated client UUID")
    custom_role_id: UUID | None = Field(None, description="Custom role narrowing the built-in role")
    mfa_enabled: bool = Field(..., description="Whether MFA is enabled")
    is_active: bool = Field(..., description="Whether the user is active")
    must_change_password: bool = Field(False, description="True until the user sets their own password")
    last_login: datetime | None = Field(None, description="Last successful login timestamp")
    created_at: datetime = Field(..., description="Account creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")


class UserListResponse(BaseModel):
    """Paginated list of users."""

    items: list[UserResponse] = Field(..., description="List of user records")
    total: int = Field(..., description="Total number of matching records")
    page: int = Field(..., description="Current page number")
    page_size: int = Field(..., description="Items per page")
    pages: int = Field(..., description="Total number of pages")