"""Health metric retention follows the platform retention policy."""
import asyncio
import uuid

from services.shared import testing


def _run(days):
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.config import settings
    from app.services import retention
    from services.shared import platform_settings as ps, rls

    async def go():
        ps.forget()
        meta = create_async_engine(settings.metadata_database_url, poolclass=NullPool)
        metrics = create_async_engine(settings.metrics_database_url, poolclass=NullPool)
        try:
            with rls.system_context():
                async with AsyncSession(meta) as m, AsyncSession(metrics) as x:
                    return await retention.apply(m, x)
        finally:
            await meta.dispose()
            await metrics.dispose()
    return asyncio.run(go())


def test_retention_deletes_only_old_readings():
    testing.owner_sql("CREATE TABLE IF NOT EXISTS platform_settings (key VARCHAR(100) PRIMARY KEY, value JSONB NOT NULL, "
                      "updated_by UUID NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())")
    testing.owner_sql("GRANT SELECT ON platform_settings TO baseline_app")
    asset = uuid.uuid4()
    for age in ("500 days", "10 days"):
        testing.owner_sql(f"INSERT INTO metric_readings (time, asset_id, metric_name, value) "
                          f"VALUES (now() - interval '{age}', $1, 'cpu', 1)", asset, db="baseline_metrics")
    testing.owner_sql("INSERT INTO platform_settings (key, value) VALUES ('retention_policy', '{\"health_days\": 0}') "
                      "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value")
    assert _run(0)["readings_deleted"] == 0
    testing.owner_sql("UPDATE platform_settings SET value = '{\"health_days\": 395}' WHERE key = 'retention_policy'")
    res = _run(395)
    assert res["health_days"] == 395 and res["readings_deleted"] >= 1
    left = testing.owner_sql("SELECT count(*) AS n FROM metric_readings WHERE asset_id=$1", asset,
                             db="baseline_metrics", fetch=True)
    assert left[0]["n"] == 1


def _policy_days():
    rows = testing.owner_sql(
        "SELECT config->>'drop_after' AS d FROM timescaledb_information.jobs "
        "WHERE proc_name = 'policy_retention' AND hypertable_name = 'metric_readings'",
        db="baseline_metrics", fetch=True)
    return [r["d"] for r in rows]


def _sync(force=True):
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.config import settings
    from app.services import retention
    from services.shared import platform_settings as ps, rls

    async def go():
        ps.forget()
        meta = create_async_engine(settings.metadata_database_url, poolclass=NullPool)
        metrics = create_async_engine(settings.metrics_database_url, poolclass=NullPool)
        try:
            with rls.system_context():
                async with AsyncSession(meta) as m, AsyncSession(metrics) as x:
                    return await retention.sync_policy(m, x, force=force)
        finally:
            await meta.dispose()
            await metrics.dispose()
    return asyncio.run(go())


def test_timescale_policy_follows_health_retention_setting():
    import os

    import app.migrate as migrate

    testing.owner_sql("CREATE EXTENSION IF NOT EXISTS timescaledb", db="baseline_metrics")
    testing.owner_sql("SELECT create_hypertable('public.metric_readings', 'time', if_not_exists => TRUE, "
                      "migrate_data => TRUE)", db="baseline_metrics")
    testing.owner_sql("INSERT INTO platform_settings (key, value) VALUES ('retention_policy', '{\"health_days\": 60}') "
                      "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value")
    # On migrate: the owner creates the function and applies the setting.
    owner, metrics_owner = os.environ["MIGRATION_DATABASE_URL"], os.environ["MIGRATION_METRICS_DATABASE_URL"]
    days = asyncio.run(migrate.current_health_days(owner))
    assert days == 60
    asyncio.run(migrate.sync_raw_retention(metrics_owner, days))
    assert _policy_days() == ["60 days"]

    # The admin changes the setting: the running service (as baseline_app) follows it.
    testing.owner_sql("UPDATE platform_settings SET value = '{\"health_days\": 730}' WHERE key = 'retention_policy'")
    assert _sync(force=False) == 730
    assert _policy_days() == ["730 days"]
    assert _sync(force=False) is None  # unchanged, nothing to do

    # 0 means keep everything: no TimescaleDB drop job at all.
    testing.owner_sql("UPDATE platform_settings SET value = '{\"health_days\": 0}' WHERE key = 'retention_policy'")
    assert _sync() == 0
    assert _policy_days() == []

    # The app role cannot change retention any other way.
    import pytest
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.config import settings

    async def direct():
        eng = create_async_engine(settings.metrics_database_url, poolclass=NullPool)
        try:
            async with eng.begin() as c:
                await c.execute(text("SELECT remove_retention_policy('public.metric_readings', if_exists => TRUE)"))
        finally:
            await eng.dispose()
    with pytest.raises(Exception):
        asyncio.run(direct())

    # Missing or invalid settings fall back to the default on migrate.
    testing.owner_sql("DELETE FROM platform_settings WHERE key = 'retention_policy'")
    assert asyncio.run(migrate.current_health_days(owner)) == 395
