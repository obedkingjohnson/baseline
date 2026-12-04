"""Database engine and session factory for report-service."""
from __future__ import annotations
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession
from services.shared.utils.database import create_engine, get_session_factory, get_session
from app.config import settings

engine = create_engine(str(settings.database_url))
SessionLocal = get_session_factory(engine)

async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session(SessionLocal):
        yield session