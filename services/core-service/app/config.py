"""Core Service configuration settings."""

from services.shared.utils.settings import SharedSettings


class CoreServiceSettings(SharedSettings):
    """Settings for the core service extending shared configuration."""

    service_name: str = "core-service"
    port: int = 8002

    # Service URLs for inter-service communication
    auth_service_url: str = "http://auth-service:8001"
    analytics_service_url: str = "http://analytics-service:8003"
    notification_service_url: str = "http://notification-service:8004"

    # MinIO configuration for script storage
    minio_endpoint: str = "minio:9000"
    minio_public_endpoint: str = "baseline.example.com/minio"
    minio_root_user: str = ""
    minio_root_password: str = ""
    minio_bucket_scripts: str = "scripts"
    minio_use_ssl: bool = False

    # Zoho CRM sync (app/services/zoho_crm.py)
    zoho_crm_api_url: str = "https://www.zohoapis.com/crm/v7"
    zoho_accounts_url: str = "https://accounts.zoho.com"
    zoho_access_token: str = ""
    zoho_client_id: str = ""
    zoho_client_secret: str = ""
    zoho_refresh_token: str = ""
    zoho_crm_module: str = "Accounts"
    zoho_crm_whatsapp_field: str = "WhatsApp_Number"
    zoho_default_country_code: str = ""  # e.g. +44, applied to national numbers
    zoho_crm_sync_interval_minutes: int = 0

    # Redis configuration for caching
    redis_url: str = "redis://redis:6379/0"


settings = CoreServiceSettings()