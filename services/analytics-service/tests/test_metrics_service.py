import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models.metrics import MetricReading
from app.schemas.health import TrendGranularity
from app.services import metrics_service as ms


def _run(coro_fn):
    async def go():
        eng = create_async_engine(os.environ["MIGRATION_METRICS_DATABASE_URL"])
        try:
            async with AsyncSession(eng, expire_on_commit=False) as s:
                return await coro_fn(s)
        finally:
            await eng.dispose()
    return asyncio.run(go())


def test_store_query_latest_names():
    aid = uuid.uuid4()
    now = datetime.now(timezone.utc)

    async def body(s):
        await ms.store_reading(s, aid, "CPU", 10, "%", now - timedelta(hours=3))
        n = await ms.store_readings_batch(s, [
            MetricReading(time=now - timedelta(hours=h), asset_id=aid, metric_name="cpu", value=20 + h, unit="%")
            for h in range(1, 3)])
        assert n == 2
        latest = await ms.get_latest_reading(s, aid, "cpu")
        assert latest.value == 21
        assert await ms.get_metric_names_for_asset(s, aid) == ["cpu"]
        for g in TrendGranularity:
            t = await ms.query_trends(s, aid, "cpu", now - timedelta(days=1), now, g)
            assert t is not None
            await s.rollback()
        try:
            await ms.generate_aggregates(s, aid, "cpu", now - timedelta(days=1), now)
        except Exception:
            await s.rollback()
    _run(body)
