"""Database engine and session factory for upload-service."""

from __future__ import annotations
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession
from services.shared.utils.database import create_engine, get_session_factory, get_session
from app.config import settings

engine = create_engine(database_url=settings.database_url, echo=settings.debug)
async_session_factory = get_session_factory(engine)
metrics_engine = create_engine(database_url=settings.metrics_database_url, echo=settings.debug)
metrics_session_factory = get_session_factory(metrics_engine)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session(async_session_factory):
        yield session


async def get_metrics_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session(metrics_session_factory):
        yield session