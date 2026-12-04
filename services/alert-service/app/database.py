"""
Alert Service Database Layer

Async engine + session factory using shared utilities.
"""

from __future__ import annotations

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from services.shared.utils.database import create_engine, get_session_factory, get_session

settings = get_settings()

engine = create_engine(settings.database_url)
session_factory = get_session_factory(engine)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    async for session in get_session(session_factory):
        yield session
