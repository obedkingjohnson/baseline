"""
Alert Service  -  FastAPI Application Entry Point

Independent microservice on port 8005 handling alert lifecycle,
escalation policies, and multi-channel notifications.
"""

from __future__ import annotations

import logging
import asyncio

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers.alerts import router as alerts_router

settings = get_settings()

# Configure structured logging
logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("alert-service")

# ── App Factory ──────────────────────────────────────────────────────

def create_app() -> FastAPI:
    """Application factory  -  callable from tests or uvicorn."""
    app = FastAPI(
        title="Baseline  -  Alert Service",
        description="Alert lifecycle, escalation policies, and multi-channel notifications (email, WhatsApp, webhook).",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS  -  tighten in production
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Routers
    from app.routers.ops import router as ops_router
    from app.routers.metric_rules import router as metric_router

    # Registered first so /groups, /oncall and /maintenance-windows are not
    # captured by /{alert_id}.
    app.include_router(metric_router, prefix="/api/v1/alerts", tags=["metric-alerts"])
    app.include_router(ops_router, prefix="/api/v1/alerts", tags=["alert-operations"])
    app.include_router(
        alerts_router,
        prefix="/api/v1/alerts",
        tags=["alerts"],
    )

    @app.get("/health", tags=["health"])
    async def health_check():
        """Kubernetes liveness / readiness probe."""
        return {"status": "ok", "service": settings.service_name}

    @app.on_event("startup")
    async def startup_event():
        from app.services.escalation_worker import escalation_loop
        from app.services.metric_worker import default_interval, metric_eval_loop
        app.state.escalation_task = asyncio.create_task(escalation_loop(60))
        app.state.metric_task = asyncio.create_task(metric_eval_loop(default_interval()))
        logger.info(
            "🚨 Alert Service starting on port %s (debug=%s)",
            settings.port,
            settings.debug,
        )

    @app.on_event("shutdown")
    async def shutdown_event():
        for name in ("escalation_task", "metric_task"):
            task = getattr(app.state, name, None)
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        from app.database import engine
        await engine.dispose()
        logger.info("Alert Service shut down")

    from services.shared.metrics import instrument

    instrument(app, "alert-service")

    return app


# ── Global instance ──────────────────────────────────────────────────

app = create_app()


from services.shared.utils.exceptions import install_exception_handlers  # noqa: E402

install_exception_handlers(app)
