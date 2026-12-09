"""Owner-side migration runner used by each service's ``python -m app.migrate``.

It runs as the table owner (``MIGRATION_DATABASE_URL``), creates or upgrades
the service's own tables, creates the non-owner application role
``baseline_app`` (password ``APP_DB_PASSWORD``) and applies FORCE RLS policies.
The running services never hold owner credentials.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Awaitable, Callable, Iterable, Optional
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from services.shared.rls import TablePolicy, apply_rls, ensure_app_role

logger = logging.getLogger("shp.migrate")

SchemaStep = Callable[[AsyncEngine], Awaitable[None]]


def owner_url(var: str = "MIGRATION_DATABASE_URL", fallback: str = "DATABASE_URL") -> str:
    url = os.getenv(var) or os.getenv(fallback)
    if not url:
        raise RuntimeError(f"{var} is not set")
    return url


def database_name(url: str) -> str:
    return urlparse(url.replace("+asyncpg", "")).path.lstrip("/")


async def migrate_database(url: str, schema: Optional[SchemaStep],
                           policies: Iterable[TablePolicy]) -> None:
    engine = create_async_engine(url, connect_args={"server_settings": {"app.rls_context": "system"}})
    try:
        for attempt in range(30):
            try:
                async with engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
                break
            except Exception:
                if attempt == 29:
                    raise
                await asyncio.sleep(2)
        policies = list(policies)
        # Every migrate job starts together. Schema DDL (ALTER TABLE) racing
        # another job's GRANT updates the same pg_class row and Postgres
        # raises "tuple concurrently updated". Hold one session lock for
        # both steps. pg_advisory_lock survives the transaction, so the
        # connection that takes it must stay open until the work finishes.
        async with engine.connect() as lock_conn:
            await lock_conn.execute(text("SELECT pg_advisory_lock(724001)"))
            await lock_conn.commit()
            try:
                if schema is not None:
                    await schema(engine)
                for attempt in range(10):
                    try:
                        async with engine.begin() as conn:
                            await ensure_app_role(conn, os.getenv("APP_DB_PASSWORD", ""), database_name(url))
                            await apply_rls(conn, policies)
                        break
                    except Exception as exc:
                        # Never re-raise the original: its message may echo the role DDL.
                        if attempt == 9:
                            detail = str(exc).split("PASSWORD", 1)[0][:400]
                            raise RuntimeError(f"role/RLS step failed: {type(exc).__name__}: {detail}") from None
                        logger.warning("role/RLS step conflicted (%s), retrying", type(exc).__name__)
                        await asyncio.sleep(1 + attempt)
            finally:
                await lock_conn.execute(text("SELECT pg_advisory_unlock(724001)"))
                await lock_conn.commit()
    finally:
        await engine.dispose()


def run(steps: list[tuple[str, Optional[SchemaStep], Iterable[TablePolicy]]]) -> int:
    """steps: (owner database url, schema step, RLS policies) per database."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    async def _all():
        for url, schema, policies in steps:
            await migrate_database(url, schema, policies)
            logger.info("migrated %s", database_name(url))

    asyncio.run(_all())
    return 0
