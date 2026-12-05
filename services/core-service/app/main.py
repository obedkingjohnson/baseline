"""Core Service FastAPI application entry-point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.responses import JSONResponse

from services.shared import rls
from app.config import settings
from app.database import async_session_factory, engine
from app.routers.assets import router as assets_router
from app.routers.clients import router as clients_router
from app.routers.system_types import router as system_types_router
from app.routers.scripts import router as scripts_router
from app.routers.settings import router as settings_router
from app.routers.assessment_settings import router as assessment_settings_router
from app.routers.workspace import router as workspace_router
from app.routers.collection import router as collection_router
from services.shared.models.base import Base  # noqa: F401  (registers models on the metadata)


logger = logging.getLogger("core-service")


# ---------------------------------------------------------------------------
# Lifespan: DB init on startup
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler.

    - On startup: create all DB tables (async) and ensure system_settings exists.
    - On shutdown: dispose the engine.
    """
    logger.info("core-service starting up ...")
    # Tables, the application role and RLS are created by `python -m app.migrate`
    # (run as the owner before the service starts).
    rls.install()

    # Ensure MinIO buckets exist
    try:
        from minio import Minio
        minio_client = Minio(
            endpoint=settings.minio_endpoint,
            access_key=settings.minio_root_user,
            secret_key=settings.minio_root_password,
            secure=settings.minio_use_ssl,
        )
        for bucket in [settings.minio_bucket_scripts]:
            if not minio_client.bucket_exists(bucket):
                minio_client.make_bucket(bucket)
                logger.info(f"Created MinIO bucket: {bucket}")
    except Exception as e:
        logger.warning(f"MinIO bucket check failed: {e}")


    logger.info("Database tables created / verified.")
    crm_task = None
    if settings.zoho_crm_sync_interval_minutes > 0:
        import asyncio

        from app.services.zoho_crm import sync_loop

        crm_task = asyncio.create_task(sync_loop(settings.zoho_crm_sync_interval_minutes))
    stale_task = None
    if settings.environment != "test":
        import asyncio

        from app.services.collection_admin import sweep_stale

        async def _stale_loop():
            while True:
                try:
                    async with async_session_factory() as session:
                        with rls.system_context():
                            await sweep_stale(session, settings)
                except Exception:
                    logger.warning("stale check-in sweep failed")
                await asyncio.sleep(60)

        stale_task = asyncio.create_task(_stale_loop())
    yield
    if crm_task:
        crm_task.cancel()
    if stale_task:
        stale_task.cancel()
    logger.info("core-service shutting down ...")
    await engine.dispose()


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Core Service",
    description="Baseline core-service: clients, business units, system groups, assets, scripts, and settings.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(clients_router, prefix="/api/v1")
app.include_router(assets_router, prefix="/api/v1")
app.include_router(system_types_router, prefix="/api/v1")
app.include_router(scripts_router, prefix="/api/v1")
app.include_router(settings_router, prefix="/api/v1")
app.include_router(assessment_settings_router, prefix="/api/v1")
app.include_router(workspace_router, prefix="/api/v1")
app.include_router(collection_router, prefix="/api/v1")


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/health", status_code=status.HTTP_200_OK, tags=["health"])
async def health_check():
    """Liveness / readiness probe endpoint."""
    return JSONResponse(
        content={
            "service": settings.service_name,
            "status": "healthy",
            "version": "1.0.0",
        }
    )

from services.shared.metrics import instrument  # noqa: E402

instrument(app, "core-service")


from services.shared.utils.exceptions import install_exception_handlers  # noqa: E402

install_exception_handlers(app)
