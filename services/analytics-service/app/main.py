"""Analytics Service - FastAPI application entrypoint.

Exposes health scoring, threshold rules, time-series trends, and
on-demand evaluation on port 8003.
"""

from __future__ import annotations

import asyncio
import os
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from services.shared.utils.exceptions import (
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)

from app.config import settings
from app.database import metadata_engine, metrics_engine
from app.routers.health import router as health_router

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("analytics.main")


# ---------------------------------------------------------------------------
# Lifespan - startup / shutdown hooks
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    logger.info(
        "🔬 Analytics Service starting on port %d | env=%s",
        settings.port,
        settings.environment,
    )

    # Verify DB connectivity at startup, with retry. A single failed
    # attempt here previously just logged a warning and moved on  -  if
    # that first attempt happened to hit a transient DNS resolution
    # blip (Docker's embedded resolver occasionally drops a lookup under
    # connection-pool churn, especially right after a restart), the
    # service would start "successfully" with an effectively cold,
    # unproven pool, and the very next real request needing a fresh
    # connection could hit the same class of failure. Retrying a few
    # times here  -  before the service starts accepting real traffic  - 
    # absorbs most of that risk at startup instead of it showing up as
    # a 500 on someone's first request.
    from sqlalchemy import text

    startup_retry_attempts = 5
    startup_retry_delay = 2.0  # seconds; doubles each attempt, capped below

    for name, engine in (
            ("metadata", metadata_engine),
            ("metrics", metrics_engine),
    ):
        last_exc: Exception | None = None
        for attempt in range(1, startup_retry_attempts + 1):
            try:
                async with engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
                logger.info("  ✓ %s DB connected (attempt %d)", name, attempt)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if attempt < startup_retry_attempts:
                    delay = min(startup_retry_delay * (2 ** (attempt - 1)), 15.0)
                    logger.warning(
                        "  ✗ %s DB unreachable (attempt %d/%d): %s  -  retrying in %.1fs",
                        name,
                        attempt,
                        startup_retry_attempts,
                        exc,
                        delay,
                    )
                    await asyncio.sleep(delay)

        if last_exc:
            # Still failed after every retry  -  log loudly but don't
            # crash startup entirely, matching the previous behavior of
            # not blocking the whole service over one DB being slow to
            # come up (e.g. during a coordinated multi-service restart).
            logger.error(
                "  ✗ %s DB still unreachable after %d attempts: %s",
                name,
                startup_retry_attempts,
                last_exc,
            )

    drainer = None
    if os.getenv("INGEST_QUEUE_ENABLED", "true").lower() == "true":
        from app.database import MetadataSessionLocal, MetricsSessionLocal
        from app.routers.health import _ingest_redis
        from app.services.ingest import drain_loop

        drainer = asyncio.create_task(drain_loop(_ingest_redis(), MetricsSessionLocal, MetadataSessionLocal))

    from app.database import MetadataSessionLocal as _Meta, MetricsSessionLocal as _Metrics
    from app.services import retention

    retention_task = asyncio.create_task(retention.loop(_Meta, _Metrics))

    yield

    retention_task.cancel()
    if drainer:
        drainer.cancel()
    # Shutdown
    logger.info("Shutting down Analytics Service …")
    await metadata_engine.dispose()
    await metrics_engine.dispose()


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Analytics Service",
    description=(
        "Baseline analytics microservice.  "
        "Health scoring engine, threshold rules, time-series metrics, and trend analysis."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------
@app.exception_handler(NotFoundError)
async def _not_found_handler(_request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(PermissionDeniedError)
async def _permission_denied_handler(
        _request: Request, exc: PermissionDeniedError
) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.exception_handler(ValidationError)
async def _validation_error_handler(
        _request: Request, exc: ValidationError
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
from app.routers.live import router as live_router
from app.routers.dashboards import router as dashboard_router
from app.routers.integrations import prom, router as integrations_router
from app.routers.intelligence import router as intelligence_router

app.include_router(health_router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(integrations_router, prefix="/api/v1")
app.include_router(intelligence_router, prefix="/api/v1")
app.include_router(prom, prefix="/api/v1")
app.include_router(live_router, prefix="/api/v1")


# ---------------------------------------------------------------------------
# Health-check endpoints
# ---------------------------------------------------------------------------
@app.get("/health", tags=["healthz"])
async def health_check() -> dict[str, str]:
    """Liveness probe - always returns 200 when the process is up."""
    return {"status": "ok", "service": settings.service_name}


@app.get("/ready", tags=["healthz"])
async def readiness_check() -> JSONResponse:
    """Readiness probe - verifies both DBs are reachable."""
    from sqlalchemy import text

    checks: dict[str, str] = {}
    status_code = 200

    for name, engine in (
            ("metadata_db", metadata_engine),
            ("metrics_db", metrics_engine),
    ):
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            checks[name] = "ok"
        except Exception as exc:
            checks[name] = f"unavailable: {exc}"
            status_code = 503

    checks["status"] = "ready" if status_code == 200 else "not_ready"
    return JSONResponse(status_code=status_code, content=checks)

from services.shared.metrics import instrument  # noqa: E402

instrument(app, "analytics-service")


from services.shared.utils.exceptions import install_exception_handlers  # noqa: E402

install_exception_handlers(app)
