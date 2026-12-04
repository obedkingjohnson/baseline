"""Report Service configuration."""
from __future__ import annotations
import os
from services.shared.utils.settings import SharedSettings
class Settings(SharedSettings):
    """Report-service settings extending the shared base."""
    service_name: str = "report-service"
    port: int = 8006
    # Celery / Redis
    celery_broker_url: str = "redis://redis:6379/0"
    celery_result_backend: str = "redis://redis:6379/0"
    # MinIO
    # Reading via os.getenv() here at module import time (after docker-compose has
    # already set the process environment) guarantees the real values are
    # used instead of silently falling back to placeholders.
    minio_endpoint: str = f"{os.getenv('MINIO_HOST', 'minio')}:{os.getenv('MINIO_PORT', '9000')}"
    minio_access_key: str = os.getenv("MINIO_ROOT_USER", "")
    minio_secret_key: str = os.getenv("MINIO_ROOT_PASSWORD", "")
    minio_reports_bucket: str = os.getenv("MINIO_BUCKET_REPORTS", "reports")
    # Public-facing host used to rewrite presigned MinIO URLs so the
    # browser can actually reach them  -  "minio:9000" only resolves inside
    # the Docker network. Nginx has a matching /reports/ location that
    # proxies back to MinIO while preserving the Host header the URL was
    # signed against, so the SigV4 signature stays valid end-to-end.
    minio_public_url: str = os.getenv("MINIO_PUBLIC_URL", "https://baseline.example.com")
    # Upstream services
    core_service_url: str = "http://core-service:8002"
    analytics_service_url: str = "http://analytics-service:8003"
settings = Settings()
