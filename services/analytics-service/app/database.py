"""Dual-engine database setup for analytics service.

- baseline_metadata  : rules, scores  (standard PostgreSQL)
- baseline_metrics   : time-series    (TimescaleDB hypertables)
"""


from services.shared.utils.database import create_engine, get_session_factory, get_session

from app.config import settings

# ---------------------------------------------------------------------------
# Engines
# ---------------------------------------------------------------------------
metadata_engine = create_engine(
    database_url=settings.metadata_database_url,
    pool_size=10,
    max_overflow=20,
)

metrics_engine = create_engine(
    database_url=settings.metrics_database_url,
    pool_size=20,
    max_overflow=40,
)

# ---------------------------------------------------------------------------
# Session factories
# ---------------------------------------------------------------------------
MetadataSessionLocal = get_session_factory(metadata_engine)
MetricsSessionLocal = get_session_factory(metrics_engine)

# ---------------------------------------------------------------------------
# Dependency-injection helpers for FastAPI
# ---------------------------------------------------------------------------
async def get_metadata_session():
    async for session in get_session(MetadataSessionLocal):
        yield session

async def get_metrics_session():
    async for session in get_session(MetricsSessionLocal):
        yield session
