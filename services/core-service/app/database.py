"""Database engine, session factory, and dependency for core-service."""

from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession
from services.shared.utils.database import create_engine, get_session_factory, get_session
from app.config import settings

engine = create_engine(str(settings.database_url))
async_session_factory = get_session_factory(engine)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async SQLAlchemy session."""
    async for session in get_session(async_session_factory):
        yield session