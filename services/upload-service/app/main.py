"""Upload service  -  FastAPI entry point (port 8004)."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import upload, analysis, collect


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Tables, the application role and RLS are created by the upload-migrate
    # job (python -m app.migrate) before the service starts.
    # Ensure MinIO bucket exists
    from app.services.minio_client import get_minio_client, MinioClientError
    try:
        client = get_minio_client()
        client.ensure_bucket_exists(settings.minio_bucket_name)
    except MinioClientError as exc:
        print(f"[startup] MinIO bucket check: {exc}")

    yield

    from app.services.minio_client import reset_minio_client
    reset_minio_client()


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Baseline  -  Upload Service",
    description=(
        "Handles file upload, validation, metadata extraction, MinIO storage, "
        "and async processing queue for health data files."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(
    upload.router,
    prefix="/api/v1",
    tags=["upload"],
)

app.include_router(
    analysis.router,
    prefix="/api/v1",
)

app.include_router(collect.router, prefix="/api/v1")


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/health", tags=["health"])
async def health_check():
    """Service health check endpoint."""
    return {
        "service": settings.service_name,
        "status": "healthy",
        "version": "1.0.0",
    }


@app.get("/", tags=["root"])
async def root():
    """Root endpoint with service info."""
    return {
        "service": settings.service_name,
        "port": settings.port,
        "docs": "/docs",
        "api": "/api/v1",
    }

from services.shared.metrics import instrument  # noqa: E402

instrument(app, "upload-service")


from services.shared.utils.exceptions import install_exception_handlers  # noqa: E402

install_exception_handlers(app)
