"""Create a service's own tables on a fresh database.

Each service owns its tables through its SQLAlchemy models. The SQL init
scripts only create databases, extensions, RLS helper functions and the
metrics hypertables, so services must create their metadata tables
themselves. ``create_all`` with ``checkfirst`` never alters an existing
table, which keeps this safe on databases that already hold data.
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import Table
from sqlalchemy.ext.asyncio import AsyncEngine

from services.shared.models.base import Base


async def ensure_tables(engine: AsyncEngine, tables: Iterable[Table]) -> None:
    table_list = list(tables)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync_conn: Base.metadata.create_all(
                sync_conn, tables=table_list, checkfirst=True
            )
        )
