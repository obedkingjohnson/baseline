"""Forward the audit trail to a SIEM (see services/shared/siem.py).

A background loop reads ``audit_logs`` in id order after a cursor kept in
Redis (``siem:audit:last_id``) and sends each batch to the configured
collectors. The cursor only moves after every collector accepted the batch,
so delivery is at least once; collectors de-duplicate on the event id
(``externalId`` in CEF, ``id`` in JSON). On first start the cursor begins
at the current end of the trail unless ``SIEM_BACKFILL=true``.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from services.shared import siem

logger = logging.getLogger("auth-service.siem")
CURSOR_KEY = "siem:audit:last_id"


async def export_once(session: AsyncSession, redis, cfg: siem.SiemConfig,
                      targets: Optional[list] = None) -> int:
    raw = await redis.get(CURSOR_KEY)
    if raw is None:
        start = 0 if os.getenv("SIEM_BACKFILL", "").lower() == "true" else \
            int((await session.execute(select(func.coalesce(func.max(AuditLog.id), 0)))).scalar())
        await redis.set(CURSOR_KEY, start)
        if start:
            return 0
        last = 0
    else:
        last = int(raw)
    rows = (await session.execute(
        select(AuditLog).where(AuditLog.id > last).order_by(AuditLog.id).limit(cfg.batch_size)
    )).scalars().all()
    if not rows:
        return 0
    sent = await asyncio.to_thread(siem.deliver, cfg, rows, targets)
    await redis.set(CURSOR_KEY, rows[-1].id)
    return sent


async def export_loop() -> None:
    from app.database import async_session_factory
    from app.dependencies import get_redis
    from services.shared import rls

    cfg = siem.SiemConfig.from_env()
    if not cfg.enabled:
        return
    rls.set_system_request()
    redis = await get_redis()
    while True:
        try:
            async with async_session_factory() as session:
                n = await export_once(session, redis, cfg)
            if n >= cfg.batch_size:
                continue  # catch up without waiting
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("SIEM export failed, will retry: %s", type(exc).__name__)
        await asyncio.sleep(cfg.interval_seconds)
