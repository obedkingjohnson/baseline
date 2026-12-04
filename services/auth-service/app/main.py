"""Auth Service  -  FastAPI application factory."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import engine
from app.routers.audit import router as audit_router
from app.routers.auth import router as auth_router
from app.routers.internal import router as internal_router
from app.routers.invites import router as invites_router
from app.routers.users import router as users_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler  -  DB setup and teardown."""
    from app.models.audit import AuditLog  # noqa: F401
    from app.models.user import User  # noqa: F401
    import asyncio

    from app.services.gdpr import retention_loop

    from app.services.siem_export import export_loop
    from services.shared.siem import SiemConfig

    SiemConfig.from_env()  # refuse to start with a broken SIEM configuration
    task = asyncio.create_task(retention_loop()) if settings.retention_interval_hours > 0 else None
    siem_task = asyncio.create_task(export_loop())
    from app.services.policy import refresh_loop

    policy_task = asyncio.create_task(refresh_loop())
    yield
    policy_task.cancel()
    siem_task.cancel()
    if task:
        task.cancel()

    await engine.dispose()


def create_app() -> FastAPI:
    """Application factory."""
    app = FastAPI(
        title="Auth Service",
        description="Baseline Authentication Service  -  handles login, MFA, RBAC, user management, and audit logging.",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    from services.shared.utils.exceptions import (
        AuthenticationError,
        AuthorizationError,
        NotFoundError,
        ValidationError,
    )

    @app.exception_handler(AuthenticationError)
    async def auth_error_handler(_, exc: AuthenticationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": str(exc)},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(AuthorizationError)
    async def authz_error_handler(_, exc: AuthorizationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"detail": str(exc)},
        )

    @app.exception_handler(NotFoundError)
    async def not_found_handler(_, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": str(exc)},
        )

    @app.exception_handler(ValidationError)
    async def validation_handler(_, exc: ValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": str(exc)},
        )

    from app.refresh_cookie import RefreshCookieMiddleware

    app.add_middleware(RefreshCookieMiddleware, max_age=settings.refresh_token_expire_days * 86400)

    app.include_router(auth_router, prefix="/api/v1")
    from app.routers.security import router as security_router

    app.include_router(security_router, prefix="/api/v1")
    from app.routers.gdpr import router as gdpr_router
    from app.routers.roles import router as roles_router

    app.include_router(gdpr_router, prefix="/api/v1")  # before /users/{user_id}
    from app.routers.consent import router as consent_router
    app.include_router(consent_router, prefix="/api/v1")  # before /users/{user_id}

    app.include_router(roles_router, prefix="/api/v1")  # before /users/{user_id}
    app.include_router(invites_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(audit_router, prefix="/api/v1")
    app.include_router(internal_router, prefix="/api/v1")

    @app.get("/health", tags=["Health"])
    async def health_check() -> dict:
        return {
            "service": settings.service_name,
            "status": "healthy",
            "version": "1.0.0",
        }

    @app.get("/", tags=["Root"])
    async def root() -> dict:
        return {
            "service": settings.service_name,
            "health": "/health",
        }

    from services.shared.metrics import instrument

    instrument(app, "auth-service")

    return app


app = create_app()