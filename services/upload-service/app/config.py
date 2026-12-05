"""Upload service configuration settings."""

from services.shared.utils.settings import SharedSettings


class Settings(SharedSettings):
    """Upload service settings extending shared base configuration."""

    service_name: str = "upload-service"
    port: int = 8004

    # MinIO configuration  -  reads from environment variables
    minio_endpoint: str = "minio:9000"
    minio_root_user: str = ""
    minio_root_password: str = ""
    minio_secure: bool = False
    minio_bucket_name: str = "uploads"

    # Redis configuration for pub/sub
    analytics_service_url: str = "http://analytics-service:8003"
    redis_host: str = "redis"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str | None = None

    # Upload configuration
    # One limit for the whole stack: MAX_UPLOAD_SIZE_MB is also read by nginx
    # (client_max_body_size) and Kong (request-size-limiting).
    max_upload_size_mb: int = 500

    @property
    def max_upload_size(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    allowed_content_types: list[str] = [
        "application/json",
        "text/xml",
        "application/xml",
        "text/csv",
        "text/plain",
        "application/octet-stream",
    ]
    allowed_extensions: list[str] = [".json", ".xml", ".csv", ".txt", ""]

    # Chunk size for streaming uploads (1 MB)
    upload_chunk_size: int = 1024 * 1024

    # Presigned URL expiry (seconds)
    presigned_url_expiry: int = 3600

    # Automatic collection limits. Tokens are created in Settings, not here.
    collection_report_max_mb: int = 100
    collection_metrics_max_bytes: int = 65536
    collection_enrol_per_minute: int = 30
    collection_report_per_hour: int = 10
    collection_metrics_per_minute: int = 120


settings = Settings()