"""Bulk metric ingestion.

Rows go to PostgreSQL in one round trip per chunk through asyncpg's
``executemany`` (pipelined prepared statement), instead of one INSERT per
reading.
"""

from __future__ import annotations

from typing import Iterable, Sequence, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

Row = Tuple  # (time, asset_id, metric_name, value, unit)

CHUNK = 1000

_SQL = text(
    "INSERT INTO metric_readings (time, asset_id, metric_name, value, unit)"
    " VALUES (:t, :a, :m, :v, :u) ON CONFLICT DO NOTHING")


def chunks(rows: Sequence[Row], size: int = CHUNK) -> Iterable[Sequence[Row]]:
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


async def insert_readings(session: AsyncSession, rows: Sequence[Row]) -> int:
    for part in chunks(list(rows)):
        await session.execute(_SQL, [{"t": t, "a": a, "m": m, "v": v, "u": u} for t, a, m, v, u in part])
    return len(rows)


# ---------------------------------------------------------------------------
# Queued ingestion: absorb bursts without holding the HTTP caller.
# ---------------------------------------------------------------------------
# Producers RPUSH one JSON message per batch to ``QUEUE``; a background
# drainer in each analytics replica takes up to ``max_messages`` at a time
# (LPOP with count, atomic, so replicas never share a message), groups rows
# by asset, writes them with ``insert_readings`` and pushes the messages
# back to the head of the queue if the database write fails, so nothing is
# lost (at-least-once; duplicates are absorbed by ON CONFLICT DO NOTHING).

import json  # noqa: E402
import logging  # noqa: E402
from datetime import datetime  # noqa: E402
from uuid import UUID  # noqa: E402

QUEUE = "ingest:readings"
MAX_QUEUE = 1_000_000  # messages; beyond this producers get 503 (back-pressure)
logger = logging.getLogger("analytics.ingest")


async def enqueue(redis, asset_id: UUID, readings: list) -> int:
    if await redis.llen(QUEUE) >= MAX_QUEUE:
        raise OverflowError("ingest queue is full")
    msg = json.dumps({"asset_id": str(asset_id), "readings": [
        {"t": r["time"].isoformat() if isinstance(r["time"], datetime) else r["time"],
         "m": r["metric_name"], "v": r["value"], "u": r.get("unit")} for r in readings]})
    return await redis.rpush(QUEUE, msg)


async def drain_once(redis, metrics_factory, meta_factory, max_messages: int = 200) -> int:
    """Write up to ``max_messages`` queued batches. Returns rows written."""
    from services.shared import rls
    from app.services import asset_tenancy

    raw = await redis.lpop(QUEUE, max_messages)
    if not raw:
        return 0
    try:
        by_asset: dict = {}
        for m in raw:
            d = json.loads(m)
            by_asset.setdefault(UUID(d["asset_id"]), []).extend(d["readings"])
        written = 0
        with rls.system_context():
            async with meta_factory() as meta:
                owners = {a: await asset_tenancy.owner_of(meta, a) for a in by_asset}
            async with metrics_factory() as session:
                for asset, rows in by_asset.items():
                    await asset_tenancy.ensure_mapping(session, asset, owners[asset], system=True)
                    written += await insert_readings(session, [
                        (datetime.fromisoformat(r["t"]), asset, r["m"], r["v"], r.get("u")) for r in rows])
                await session.commit()
        return written
    except Exception:
        # Put the messages back in their original order for the next attempt.
        await redis.lpush(QUEUE, *reversed(raw))
        raise


async def drain_loop(redis, metrics_factory, meta_factory, idle_seconds: float = 0.5) -> None:
    import asyncio

    while True:
        try:
            n = await drain_once(redis, metrics_factory, meta_factory)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("ingest drain failed, will retry: %s", type(exc).__name__)
            n = 0
            await asyncio.sleep(2)
        if n == 0:
            await asyncio.sleep(idle_seconds)
