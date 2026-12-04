"""Report-service FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models.report import ReportTemplate, ReportTemplateType
from app.routers.reports import router as reports_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
)
logger = logging.getLogger("report_service")

# Default description shown for each template type if none is seeded manually.
_DEFAULT_TEMPLATE_DESCRIPTIONS: dict[ReportTemplateType, str] = {
    ReportTemplateType.executive: "Executive summary report",
    ReportTemplateType.compliance: "Compliance audit report",
    ReportTemplateType.capacity: "Capacity planning report",
    ReportTemplateType.incident: "Incident analysis report",
    ReportTemplateType.custom: "Custom report",
}


async def _seed_report_templates() -> None:
    """Ensure all ReportTemplateType values have a corresponding row.

    Runs on every startup. Cheap no-op if templates already exist  - 
    only inserts whichever type(s) are missing, so it's safe to run
    repeatedly and won't duplicate rows on redeploys/restarts.
    """
    async with SessionLocal() as session:
        result = await session.execute(select(ReportTemplate.name))
        existing = {row[0] for row in result.all()}

        missing = [t for t in ReportTemplateType if t not in existing]
        if not missing:
            return

        for template_type in missing:
            session.add(
                ReportTemplate(
                    name=template_type,
                    description=_DEFAULT_TEMPLATE_DESCRIPTIONS[template_type],
                    parameters_schema={},
                )
            )
        await session.commit()
        logger.info(
            "Seeded %d missing report template(s): %s",
            len(missing),
            ", ".join(t.value for t in missing),
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        await _seed_report_templates()
    except Exception:
        # Don't crash the service if seeding fails (e.g. table not yet
        # migrated)  -  log it clearly so it shows up in `docker logs`,
        # since /reports/templates returning empty is a much easier
        # symptom to diagnose than the service failing to boot at all.
        logger.exception("Failed to seed report templates on startup")
    yield


app = FastAPI(
    title="Baseline  -  Report Service",
    description="Report template management, PDF generation, and scheduled execution.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

from app.routers.builder import router as builder_router  # noqa: E402

app.include_router(builder_router, prefix="/api/v1")  # before /reports/{report_id}
app.include_router(reports_router, prefix="/api/v1")


@app.get("/health", tags=["Health"])
async def health_check() -> dict:
    """Liveness/readiness probe endpoint."""
    return {"status": "ok", "service": settings.service_name}

from services.shared.metrics import instrument  # noqa: E402

instrument(app, "report-service")


from services.shared.utils.exceptions import install_exception_handlers  # noqa: E402

install_exception_handlers(app)
