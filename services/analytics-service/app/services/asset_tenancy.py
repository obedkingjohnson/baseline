"""Keep ``metric_asset_tenants`` (metrics database) in step with the owning
client of each asset (``assets.tenant_id`` in the metadata database).

The RLS policies on every metrics table look the tenant up here, so a
metric row is only visible to (and writable by) the client that owns its
asset, to platform administrators and to trusted system code.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_OWNER = text("SELECT tenant_id FROM assets WHERE id = :a")

# A tenant may only ever add its own mapping (RLS WITH CHECK) and cannot
# overwrite another tenant's row (DO NOTHING). System callers re-point a
# mapping when an asset moves to another client.
_INSERT = text(
    "INSERT INTO metric_asset_tenants (asset_id, client_id, updated_at) VALUES (:a, :c, :t)"
    " ON CONFLICT (asset_id) DO NOTHING")
_UPSERT = text(
    "INSERT INTO metric_asset_tenants (asset_id, client_id, updated_at) VALUES (:a, :c, :t)"
    " ON CONFLICT (asset_id) DO UPDATE SET client_id = EXCLUDED.client_id, updated_at = EXCLUDED.updated_at"
    " WHERE metric_asset_tenants.client_id IS DISTINCT FROM EXCLUDED.client_id")


async def owner_of(meta_session: AsyncSession, asset_id: UUID) -> Optional[UUID]:
    return (await meta_session.execute(_OWNER, {"a": asset_id})).scalar()


async def ensure_mapping(metrics_session: AsyncSession, asset_id: UUID,
                         client_id: Optional[UUID], *, system: bool = False) -> None:
    await metrics_session.execute(_UPSERT if system else _INSERT,
                                  {"a": asset_id, "c": client_id, "t": datetime.now(timezone.utc)})


async def sync_from_metadata(metadata_url: str, metrics_url: str) -> int:
    """Owner-side backfill run by ``app.migrate``: copy every asset's tenant.

    Goes through SQLAlchemy rather than raw asyncpg so multi-host URLs with
    ``target_session_attrs=read-write`` (the HA layout) work."""
    from sqlalchemy import text as _text
    from sqlalchemy.ext.asyncio import create_async_engine

    src = create_async_engine(metadata_url)
    try:
        async with src.connect() as conn:
            if not (await conn.execute(_text("SELECT to_regclass('public.assets')"))).scalar():
                return 0
            rows = (await conn.execute(_text("SELECT id, tenant_id FROM assets"))).all()
    finally:
        await src.dispose()
    if not rows:
        return 0
    dst = create_async_engine(metrics_url)
    try:
        async with dst.begin() as conn:
            await conn.execute(_text(
                "INSERT INTO metric_asset_tenants (asset_id, client_id, updated_at) VALUES (:a, :c, now())"
                " ON CONFLICT (asset_id) DO UPDATE SET client_id = EXCLUDED.client_id, updated_at = now()"),
                [{"a": r[0], "c": r[1]} for r in rows])
    finally:
        await dst.dispose()
    return len(rows)
