"""
Shared async database utilities for all microservices.

Each service imports create_engine() and get_session() with its own database URL.
All services connect to the same TimescaleDB instance but use separate schemas.
"""

from __future__ import annotations

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def create_engine(database_url: str, **kwargs):
    """Create an async SQLAlchemy engine with sensible defaults.

    Also installs the RLS hook so every session transaction carries the
    caller's tenant settings (see services.shared.rls).
    """
    from services.shared import rls

    rls.install()
    return create_async_engine(
        database_url,
        pool_size=kwargs.get("pool_size", 10),
        max_overflow=kwargs.get("max_overflow", 20),
        pool_timeout=kwargs.get("pool_timeout", 30),
        pool_recycle=kwargs.get("pool_recycle", 1800),
        # Tests a pooled connection before handing it out and silently
        # replaces it if dead  -  helps with STALE connections (e.g. the DB
        # restarted, or a connection sat idle past a firewall timeout).
        # This does NOT retry a brand-new connection's initial DNS/TCP
        # handshake if that specific attempt fails (there's no existing
        # connection yet to "ping")  -  see the startup warm-up pattern in
        # main.py for that case instead. Retrying mid-request inside
        # get_session() below was tried and reverted  -  it's unsafe: if
        # the failure happens after the session is already yielded to
        # the caller (e.g. at commit() time), retrying breaks FastAPI's
        # dependency-generator contract (it only calls the generator
        # once for the yielded value, so a second internal yield is
        # never consumed and the generator hangs).
        pool_pre_ping=kwargs.get("pool_pre_ping", True),
        echo=kwargs.get("echo", False),
    )


def get_session_factory(engine):
    """Create an async session factory bound to the engine."""
    return async_sessionmaker(
        engine,
        class_=AsyncSession,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


async def get_session(session_factory) -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session. Use as FastAPI dependency."""
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()