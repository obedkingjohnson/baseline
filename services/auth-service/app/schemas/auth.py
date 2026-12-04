"""Pydantic schemas for authentication endpoints."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    """Request body for user login."""

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "email": "admin@baseline.pro",
            "password": "SecurePass123!",
        }
    })

    email: EmailStr = Field(..., description="User email address")
    password: str = Field(..., min_length=8, description="User password")


class LoginResponse(BaseModel):
    """Response for login  -  either full tokens or an MFA challenge.

    When mfa_required is True, the client must POST /auth/mfa with
    the temp_token and TOTP code to receive the real JWT pair.
    """

    access_token: str | None = Field(None, description="JWT access token (if MFA not required)")
    refresh_token: str | None = Field(None, description="JWT refresh token (if MFA not required)")
    token_type: str = Field(default="bearer", description="Token type")
    mfa_required: bool = Field(False, description="Whether MFA verification is required")
    temp_token: str | None = Field(None, description="Short-lived token for MFA verification")


# ---------------------------------------------------------------------------
# MFA
# ---------------------------------------------------------------------------

class MFAVerifyRequest(BaseModel):
    """Request body for MFA TOTP verification."""

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "temp_token": "eyJhbGciOiJIUzI1NiIs...",
            "totp_code": "123456",
        }
    })

    temp_token: str = Field(..., description="Short-lived JWT temp token from login")
    totp_code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$", description="6-digit TOTP code")


class MFACodeRequest(BaseModel):
    """A TOTP code from an already signed-in user (MFA enrolment)."""

    totp_code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$", description="6-digit TOTP code")


class MFAVerifyResponse(BaseModel):
    """Response after successful MFA verification."""

    access_token: str = Field(..., description="JWT access token")
    refresh_token: str = Field(..., description="JWT refresh token")
    token_type: str = Field(default="bearer", description="Token type")


class MFASetupResponse(BaseModel):
    """Response containing MFA setup information."""

    secret: str = Field(..., description="Raw TOTP secret (display once for backup)")
    qr_uri: str = Field(..., description="otpauth:// URI for QR code generation")


class MFADisableRequest(BaseModel):
    """Request body for disabling MFA."""

    password: str = Field(..., description="Current password for confirmation")
    totp_code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$", description="Current 6-digit TOTP code")


# ---------------------------------------------------------------------------
# Token refresh
# ---------------------------------------------------------------------------

class TokenRefreshRequest(BaseModel):
    """Request body for token refresh."""

    refresh_token: str | None = Field(None, description="Refresh token; omit to use the httpOnly cookie")


class LogoutRequest(BaseModel):
    """Optional body for logout: the refresh token to revoke as well."""

    refresh_token: str | None = Field(None, description="Refresh token to revoke")


class SSOExchangeRequest(BaseModel):
    """One-time code handed to the frontend after Microsoft sign-in."""

    code: str = Field(..., min_length=16, max_length=128)


class TokenResponse(BaseModel):
    """Standard token pair response."""

    access_token: str = Field(..., description="JWT access token")
    refresh_token: str = Field(..., description="JWT refresh token")
    token_type: str = Field(default="bearer", description="Token type")


# ---------------------------------------------------------------------------
# Password change
# ---------------------------------------------------------------------------

class PasswordChangeRequest(BaseModel):
    """Request body for password change."""

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "old_password": "CurrentPass123!",
            "new_password": "NewSecurePass456!",
        }
    })

    old_password: str = Field(..., description="Current password")
    new_password: str = Field(..., min_length=8, max_length=256, description="New password (rules: Settings > Security password policy)")
