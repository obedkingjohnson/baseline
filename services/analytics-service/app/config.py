"""Analytics service configuration extending shared settings."""

import os

from services.shared.utils.settings import SharedSettings


def _build_metadata_url() -> str:
    """Reuse the real, already-correct DATABASE_URL as-is.

    Every other service in this stack connects to baseline_metadata via
    DATABASE_URL (real host "timescaledb", real credentials)  -  the
    previous hardcoded default here pointed at a nonexistent host
    ("postgres") with placeholder credentials, which is why this always
    failed with a DNS resolution error the moment anything actually
    needed to write to this database.
    """
    url = os.getenv("DATABASE_URL")
    if url:
        return url
    return "postgresql+asyncpg://baseline:baseline@postgres:5432/baseline_metadata"


def _build_metrics_url() -> str:
    """Build the metrics DB URL from the same real host/credentials as
    DATABASE_URL, swapping only the database name for METRICS_DB.

    The previous hardcoded default had the right hostname but the wrong
    (placeholder) username/password, which is why this always failed
    with a password authentication error.
    """
    base_url = os.getenv("DATABASE_URL")
    metrics_db_name = os.getenv("METRICS_DB", "baseline_metrics")
    if base_url and "/" in base_url:
        # Replace everything after the last "/" (the database name) with
        # the metrics database name, preserving scheme/user/pass/host/port.
        prefix = base_url.rsplit("/", 1)[0]
        return f"{prefix}/{metrics_db_name}"
    return f"postgresql+asyncpg://baseline:baseline@timescaledb:5432/{metrics_db_name}"


class AnalyticsSettings(SharedSettings):
    """Analytics-service settings with service-specific defaults."""

    service_name: str = "analytics-service"
    port: int = 8003

    # ---- Databases ---------------------------------------------------------
    # baseline_metadata  -- rules, scores, thresholds
    metadata_database_url: str = _build_metadata_url()
    # baseline_metrics   -- time-series hypertable
    metrics_database_url: str = _build_metrics_url()

    # ---- Redis (caching + async queue) -------------------------------------
    redis_url: str = "redis://redis:6379/2"

    # ---- Scoring defaults --------------------------------------------------
    default_weights: dict[str, float] = {
        "cpu": 0.25,
        "memory": 0.25,
        "disk": 0.20,
        "network": 0.15,
        "services": 0.15,
    }

    # ---- Trend analysis ----------------------------------------------------
    trend_aggregation_hours: int = 1
    default_trend_days: int = 7


settings = AnalyticsSettings()