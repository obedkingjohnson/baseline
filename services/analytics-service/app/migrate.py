"""Owner-side migration for analytics-service.

Metadata database: health tables with RLS. Health scores inherit the
tenant of their asset. Metrics database: the hypertables are created by the
TimescaleDB init scripts. Metric rows carry only an asset id and the asset
table is in the other database, so the owning client of every asset is
copied into ``metric_asset_tenants`` and every metrics table gets FORCE RLS
through that mapping. The continuous aggregate ``metrics_hourly`` cannot
carry RLS, so the application role is denied access to it.
"""

import logging
import os
import sys

from services.shared.migrate import owner_url, run
from services.shared.rls import column_policy, lookup_policy, parent_policy
from services.shared.schema import ensure_tables
from app.models.health import HealthRule, HealthScore

POLICIES = [
    column_policy("health_rules", "client_id"),
    parent_policy("health_scores", "asset_id", "assets"),
    column_policy("live_dashboards", "client_id"),
    column_policy("discovered_hosts", "client_id"),
    column_policy("synthetic_checks", "client_id"),
    column_policy("check_results", "client_id"),
    column_policy("live_logs", "client_id"),
]

METRICS_POLICIES = [
    column_policy("metric_asset_tenants", "client_id"),
    lookup_policy("metric_readings", "asset_id", "metric_asset_tenants"),
    lookup_policy("metric_baselines", "asset_id", "metric_asset_tenants"),
    lookup_policy("metric_aggregates", "asset_id", "metric_asset_tenants", optional=True),
    lookup_policy("metrics", "asset_id", "metric_asset_tenants", optional=True),
    # live_samples and live_processes carry no RLS so TimescaleDB can compress
    # them. The app role reaches them only through the tenant-checked views
    # and write functions in services/shared/live_schema.py.
]


DASHBOARD_SQL = """
CREATE TABLE IF NOT EXISTS live_dashboards (
    id UUID PRIMARY KEY,
    name VARCHAR(160) NOT NULL,
    client_id UUID NULL,
    owner_id UUID NOT NULL,
    shared BOOLEAN NOT NULL DEFAULT FALSE,
    template_key VARCHAR(64) NULL,
    document JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_live_dashboards_client ON live_dashboards (client_id);
CREATE INDEX IF NOT EXISTS ix_live_dashboards_owner ON live_dashboards (owner_id);
"""


async def metadata_schema(engine):
    from sqlalchemy import text

    await ensure_tables(engine, [HealthRule.__table__, HealthScore.__table__])
    from app.services.integrations_schema import INTEGRATIONS_SQL

    async with engine.begin() as conn:
        for statement in [part.strip() for part in DASHBOARD_SQL.split(";") if part.strip()]:
            await conn.execute(text(statement))
        for statement in [part.strip() for part in INTEGRATIONS_SQL.split(";") if part.strip()]:
            await conn.execute(text(statement))


async def metrics_schema(engine):
    """Readings are normally created (as hypertables) by the
    TimescaleDB init scripts; create them here only if missing. Baselines
    are a plain table owned by this service."""
    from app.models.metrics import MetricAssetTenant, MetricBaseline, MetricReading
    from app.services.asset_tenancy import sync_from_metadata

    await ensure_tables(engine, [MetricReading.__table__, MetricBaseline.__table__,
                                 MetricAssetTenant.__table__])
    await sync_from_metadata(owner_url(), str(engine.url.render_as_string(hide_password=False)))
    from services.shared.live_schema import LIVE_1H_DAYS, LIVE_5M_DAYS, LIVE_RAW_DAYS, apply as apply_live

    async with engine.connect() as conn:
        switched = conn.execution_options(isolation_level="AUTOCOMMIT")
        if hasattr(switched, "__await__"):
            switched = await switched
        await apply_live(switched, raw_days=_live_days("LIVE_RAW_RETENTION_DAYS", LIVE_RAW_DAYS),
                         rollup_5m_days=_live_days("LIVE_ROLLUP_5M_RETENTION_DAYS", LIVE_5M_DAYS),
                         rollup_1h_days=_live_days("LIVE_ROLLUP_1H_RETENTION_DAYS", LIVE_1H_DAYS))


# TimescaleDB drops whole raw chunks on its own schedule, so its retention
# policy must match Settings > Security > Data retention (health_days), or it
# would delete readings the admin asked to keep. Only the table owner may
# change a policy, so the app role gets this one narrow SECURITY DEFINER
# function and calls it when the setting changes (app/services/retention.py).
RAW_TABLES = ("metrics", "metric_readings")
RETENTION_FUNCTION = """
CREATE OR REPLACE FUNCTION public.baseline_set_raw_retention(days integer)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $fn$
DECLARE
    t text;
    n integer := 0;
BEGIN
    IF days IS NULL OR days < 0 THEN
        RAISE EXCEPTION 'retention days must be 0 or more';
    END IF;
    FOREACH t IN ARRAY ARRAY['metrics', 'metric_readings'] LOOP
        IF EXISTS (SELECT 1 FROM timescaledb_information.hypertables
                   WHERE hypertable_schema = 'public' AND hypertable_name = t) THEN
            PERFORM remove_retention_policy(format('public.%I', t)::regclass, if_exists => TRUE);
            IF days > 0 THEN
                PERFORM add_retention_policy(format('public.%I', t)::regclass, make_interval(days => days));
            END IF;
            n := n + 1;
        END IF;
    END LOOP;
    RETURN n;
END
$fn$
"""


async def current_health_days(metadata_url: str) -> int:
    """health_days from the platform retention policy (default if unset)."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from services.shared import platform_settings as ps

    engine = create_async_engine(metadata_url)
    try:
        async with engine.connect() as conn:
            if not (await conn.execute(text("SELECT to_regclass('public.platform_settings')"))).scalar():
                return int(ps.RETENTION_DEFAULTS["health_days"])
            row = (await conn.execute(text("SELECT value FROM platform_settings WHERE key = :k"),
                                      {"k": ps.RETENTION_KEY})).scalar()
            merged = {**ps.RETENTION_DEFAULTS, **(row or {})}
            return int(merged.get("health_days") or 0)
    finally:
        await engine.dispose()


async def sync_raw_retention(metrics_url: str, days: int) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(metrics_url)
    try:
        async with engine.begin() as conn:
            if (await conn.execute(text("SELECT count(*) FROM pg_extension WHERE extname = 'timescaledb'"))).scalar():
                await conn.execute(text(RETENTION_FUNCTION))
                await conn.execute(text("REVOKE ALL ON FUNCTION public.baseline_set_raw_retention(integer) FROM PUBLIC"))
                await conn.execute(text("GRANT EXECUTE ON FUNCTION public.baseline_set_raw_retention(integer) TO baseline_app"))
                await conn.execute(text("SELECT public.baseline_set_raw_retention(:d)"), {"d": days})
    finally:
        await engine.dispose()


def _live_days(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        return default


async def lock_down_metrics(url: str) -> None:
    """Run after the role exists: no unchecked path to metric data.

    Continuous aggregates cannot carry RLS, and TimescaleDB will not compress
    a table that has it, so the live tables have none. The application role
    is limited to the tenant-checked views and the write functions.
    """
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from services.shared.live_schema import (
        COMPRESSION, LOCKDOWN, READ_VIEWS, UNLOCK_RLS, WRITE_FUNCTION_SIGNATURES, _exec,
    )

    async def exists(conn, name: str) -> bool:
        return bool((await conn.execute(text(f"SELECT to_regclass('public.{name}')"))).scalar())

    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            for name in ("metrics_hourly", *LOCKDOWN):
                if await exists(conn, name):
                    await conn.execute(text(f"REVOKE ALL ON public.{name} FROM baseline_app"))
            for view in READ_VIEWS:
                if await exists(conn, view):
                    await conn.execute(text(f"GRANT SELECT ON public.{view} TO baseline_app"))
            for signature in WRITE_FUNCTION_SIGNATURES:
                if (await conn.execute(text(f"SELECT to_regprocedure('{signature}')"))).scalar():
                    await conn.execute(text(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC"))
                    await conn.execute(text(f"GRANT EXECUTE ON FUNCTION {signature} TO baseline_app"))
            if (await conn.execute(text(
                    "SELECT to_regprocedure('public.baseline_set_live_retention(integer, integer, integer)')"))).scalar():
                await conn.execute(text(
                    "REVOKE ALL ON FUNCTION public.baseline_set_live_retention(integer, integer, integer) FROM PUBLIC"))
                await conn.execute(text(
                    "GRANT EXECUTE ON FUNCTION public.baseline_set_live_retention(integer, integer, integer) TO baseline_app"))
            # Client data retention purge (services/shared/client_retention.py).
            from services.shared import client_retention

            await conn.execute(text(client_retention.METRICS_PURGE_FUNCTION))
            for grant in client_retention.METRICS_PURGE_FUNCTION_GRANTS:
                await conn.execute(text(grant))
            if await exists(conn, "live_samples"):
                await _exec(conn, UNLOCK_RLS)
                # The savepoint keeps a refused compression setting from
                # aborting the grants above.
                try:
                    async with conn.begin_nested():
                        await _exec(conn, COMPRESSION)
                except Exception as exc:
                    logging.getLogger("analytics.migrate").warning(
                        "live compression policy was not added: %s", exc)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    steps = [(owner_url(), metadata_schema, POLICIES)]
    metrics = os.getenv("MIGRATION_METRICS_DATABASE_URL")
    if metrics:
        steps.append((metrics, metrics_schema, METRICS_POLICIES))
    code = run(steps)
    if metrics:
        import asyncio

        asyncio.run(lock_down_metrics(metrics))
        asyncio.run(sync_raw_retention(metrics, asyncio.run(current_health_days(owner_url()))))
    sys.exit(code)
