"""Auth Service Configuration."""

from pydantic import model_validator
from pydantic_settings import SettingsConfigDict

from services.shared.utils.settings import SharedSettings


class Settings(SharedSettings):
    """Auth service settings extending shared base."""

    service_name: str = "auth-service"
    port: int = 8001
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    mfa_totp_issuer: str = "Baseline"
    argon2_time_cost: int = 2
    argon2_memory_cost: int = 65536

    # GDPR retention (app/services/gdpr.py). 0 disables a rule.
    audit_retention_days: int = 2555  # 7 years (NFR 7.5)
    erase_deactivated_after_days: int = 0
    retention_interval_hours: int = 24

    # Base URL
    FRONTEND_URL: str = "http://localhost:3000"

    # Microsoft SSO (empty values disable SSO)
    MICROSOFT_TENANT_ID: str = ""
    MICROSOFT_CLIENT_ID: str = ""
    MICROSOFT_CLIENT_SECRET: str = ""
    MICROSOFT_REDIRECT_URI: str = ""

    # Generic OIDC. Empty issuer disables it. Microsoft sign-in is unchanged.
    OIDC_ISSUER: str = ""
    OIDC_CLIENT_ID: str = ""
    OIDC_CLIENT_SECRET: str = ""
    OIDC_REDIRECT_URI: str = ""

    # SAML 2.0 POST binding. Empty IdP URL disables it.
    SAML_IDP_SSO_URL: str = ""
    SAML_IDP_CERT: str = ""
    SAML_SP_ENTITY_ID: str = ""
    SAML_ACS_URL: str = ""

    # MFA temp token expiry (minutes)
    mfa_temp_token_expire_minutes: int = 5

    # Login throttling: failures allowed per window, per account and per IP
    login_max_failures_per_account: int = 5
    login_max_failures_per_ip: int = 20
    login_failure_window_seconds: int = 900

    # One-time SSO state and result codes (seconds)
    sso_state_ttl_seconds: int = 600
    sso_code_ttl_seconds: int = 60

    @property
    def redis_url_effective(self) -> str:
        return self.session_redis_url

    model_config = SettingsConfigDict(
        env_prefix="AUTH_",
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )

    @model_validator(mode="after")
    def _check_mfa_key(self):
        if self.environment.lower() not in ("test", "development", "dev"):
            if len(self.mfa_encryption_key or "") < 32:
                raise ValueError("MFA_ENCRYPTION_KEY must be set (at least 32 characters)")
            if self.mfa_encryption_key == self.secret_key:
                raise ValueError("MFA_ENCRYPTION_KEY must differ from JWT_SECRET_KEY")
        return self


settings = Settings()
