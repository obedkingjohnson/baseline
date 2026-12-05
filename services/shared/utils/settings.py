"""
Shared Pydantic Settings base for all microservices.

Each service extends this with its own service-specific settings.
"""

from __future__ import annotations


from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_PREFIXES = ("add-", "change-me", "changeme", "replace-")


class SharedSettings(BaseSettings):
    """Base settings shared across all microservices."""

    # Database
    database_url: str = "postgresql+asyncpg://baseline_admin:password@timescaledb:5432/baseline_metadata"
    metrics_database_url: str = "postgresql+asyncpg://baseline_admin:password@timescaledb:5432/baseline_metrics"

    # Redis
    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str = "redis://redis:6379/1"
    celery_result_backend: str = "redis://redis:6379/2"

    # Security. JWT signing key, MFA encryption key and the internal
    # service token are three separate secrets. Read from plain env names
    # (validation_alias bypasses any service env_prefix such as AUTH_).
    secret_key: str = Field(
        default="add-secret-key-to-env-64-char-minimum-required",
        validation_alias=AliasChoices("JWT_SECRET_KEY", "AUTH_SECRET_KEY", "SECRET_KEY"),
    )
    mfa_encryption_key: str = Field(default="", validation_alias=AliasChoices("MFA_ENCRYPTION_KEY"))
    # Old SECRET_KEY, only needed to read TOTP secrets enrolled before the key split.
    legacy_mfa_encryption_key: str = Field(default="", validation_alias=AliasChoices("LEGACY_MFA_ENCRYPTION_KEY"))
    internal_service_token: str = Field(default="", validation_alias=AliasChoices("INTERNAL_SERVICE_TOKEN"))
    session_redis_url: str = Field(
        default="redis://redis:6379/0", validation_alias=AliasChoices("SESSION_REDIS_URL", "REDIS_URL")
    )
    token_denylist_prefix: str = "auth:denylist"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # MinIO
    minio_host: str = "minio"
    minio_port: int = 9000
    minio_root_user: str = ""
    minio_root_password: str = ""
    minio_use_ssl: bool = False

    # Service discovery (other services)
    auth_service_url: str = "http://auth-service:8001"
    core_service_url: str = "http://core-service:8002"
    analytics_service_url: str = "http://analytics-service:8003"
    upload_service_url: str = "http://upload-service:8004"
    alert_service_url: str = "http://alert-service:8005"
    report_service_url: str = "http://report-service:8006"

    # Notifications
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@baseline.local"

    # Browser origins allowed by CORS. The SPA is served from the same
    # origin as the API (nginx), so this is empty by default.
    cors_origins: list[str] = Field(default_factory=list, validation_alias=AliasChoices("CORS_ORIGINS"))

    # Application
    debug: bool = False
    environment: str = Field(default="production", validation_alias=AliasChoices("ENVIRONMENT", "AUTH_ENVIRONMENT"))
    # Public HTTPS origin used in automatic collection install commands.
    public_origin: str = "https://baseline.example.com"

    @model_validator(mode="after")
    def _check_secrets(self):
        """Fail closed in production when keys are missing or placeholders."""
        if self.environment.lower() in ("test", "development", "dev"):
            return self
        problems = []
        key = self.secret_key or ""
        if len(key) < 32 or key.lower().startswith(_PLACEHOLDER_PREFIXES):
            problems.append("JWT_SECRET_KEY must be set to a random value of at least 32 characters")
        if not self.internal_service_token or len(self.internal_service_token) < 32:
            problems.append("INTERNAL_SERVICE_TOKEN must be set (at least 32 characters)")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )
