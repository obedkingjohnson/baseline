"""Health metric retention (Settings > Security > Data retention).

Raw readings and aggregates older than ``health_days`` from the platform
retention policy are deleted from the metrics database, and health scores
older than that from the metadata database. 0 keeps everything. Runs
once a day from the service lifespan; safe to run on several replicas.

TimescaleDB's own retention policy on the raw hypertables is kept equal to
``health_days`` too: it is set on migrate and re-applied within
``POLICY_CHECK_SECONDS`` of an admin changing the setting.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from services.shared import platform_settings as ps

logger = logging.getLogger("analytics.retention")
INTERVAL_SECONDS = 24 * 3600
POLICY_CHECK_SECONDS = 300
_applied_policy_days: int | None = None


async def health_days(meta_session) -> int:
    rules = await ps.load(meta_session, ps.RETENTION_KEY, ps.RETENTION_DEFAULTS, fresh=True)
    return int(rules.get("health_days") or 0)


async def sync_policy(meta_session, metrics_session, force: bool = False) -> int | None:
    """Make the TimescaleDB raw retention policy match health_days.

    Returns the days applied, or None when nothing changed. Uses the
    owner-defined function created by app.migrate (absent on plain Postgres).
    """
    global _applied_policy_days
    days = await health_days(meta_session)
    if not force and days == _applied_policy_days:
        return None
    exists = (await metrics_session.execute(
        text("SELECT to_regprocedure('public.baseline_set_raw_retention(integer)')"))).scalar()
    if not exists:
        return None
    await metrics_session.execute(text("SELECT public.baseline_set_raw_retention(:d)"), {"d": days})
    await metrics_session.commit()
    _applied_policy_days = days
    logger.info("TimescaleDB raw retention policy set to %s days", days or "unlimited (0)")
    return days


async def apply(meta_session, metrics_session, now: datetime | None = None) -> dict:
    rules = await ps.load(meta_session, ps.RETENTION_KEY, ps.RETENTION_DEFAULTS, fresh=True)
    days = int(rules.get("health_days") or 0)
    result = {"health_days": days, "readings_deleted": 0, "aggregates_deleted": 0, "scores_deleted": 0}
    if days <= 0:
        return result
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)

    async def purge(session, table: str, column: str) -> int:
        # Only tables that exist in this deployment (aggregates are optional).
        if not (await session.execute(text("SELECT to_regclass(:t)"), {"t": f"public.{table}"})).scalar():
            return 0
        r = await session.execute(text(f"DELETE FROM {table} WHERE {column} < :c"), {"c": cutoff})
        return r.rowcount or 0

    result["readings_deleted"] = await purge(metrics_session, "metric_readings", "time")
    result["aggregates_deleted"] = await purge(metrics_session, "metric_aggregates", "time")
    await metrics_session.commit()
    result["scores_deleted"] = await purge(meta_session, "health_scores", "computed_at")
    await meta_session.commit()
    logger.info("Metric retention applied: %s", result)
    return result


async def loop(meta_factory, metrics_factory) -> None:
    from services.shared import rls

    rls.set_system_request()
    await asyncio.sleep(60)  # let the service settle after start
    loop_time = asyncio.get_running_loop().time
    next_purge = 0.0
    while True:
        try:
            async with meta_factory() as meta, metrics_factory() as metrics:
                await sync_policy(meta, metrics)
                from app.services.live_query import sync_live_retention
                await sync_live_retention(meta, metrics)
                if loop_time() >= next_purge:
                    await apply(meta, metrics)
                    next_purge = loop_time() + INTERVAL_SECONDS
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Metric retention run failed")
        await asyncio.sleep(POLICY_CHECK_SECONDS)
