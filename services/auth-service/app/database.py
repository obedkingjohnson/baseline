"""Database configuration for auth-service."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

# Create async engine using settings.database_url
engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    pool_pre_ping=True,
    pool_size=20,
    max_overflow=10,
)

# Create session factory
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def set_tenant_context(session: AsyncSession, tenant_id: str | None) -> None:
    """Execute SET app.current_tenant after connection for RLS policies."""
    if tenant_id:
        await session.execute(
            text("SELECT set_config('app.current_tenant', :tenant, true)"),
            {"tenant": str(tenant_id)},
        )
    else:
        await session.execute(text("SELECT set_config('app.current_tenant', '', true)"))


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency: yield an async database session with tenant context."""
    async with async_session_factory() as session:
        yield session


async def get_db_with_tenant(
    request: Request,
) -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency: yield a DB session with tenant context from request state."""
    tenant_id = getattr(request.state, "tenant_id", None)
    async with async_session_factory() as session:
        if tenant_id:
            await set_tenant_context(session, tenant_id)
        yield session


@asynccontextmanager
async def get_session_ctx() -> AsyncGenerator[AsyncSession, None]:
    """Context manager for DB sessions outside of request context."""
    async with async_session_factory() as session:
        yield session
