"""TimescaleDB schema for live host metrics.

Raw samples stay for 14 days, 5-minute rollups for 90 days, and 1-hour
rollups for 13 months. Those periods are the defaults. ``baseline_set_live_retention``
replaces them when an administrator changes the setting.

Continuous aggregates cannot carry row-level security, so the application
role reads ``live_samples_5m_v`` and ``live_samples_1h_v``. Those views
repeat the tenant check. The raw hypertables use the normal metrics RLS
policy through ``metric_asset_tenants``.
"""

from __future__ import annotations

LIVE_RAW_DAYS = 14
LIVE_5M_DAYS = 90
LIVE_1H_DAYS = 395

FUNCTIONS = """
CREATE OR REPLACE FUNCTION public.baseline_current_client() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT NULLIF(current_setting('app.current_client_id', true), '')::uuid
$$;
CREATE OR REPLACE FUNCTION public.baseline_is_platform_admin() RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(current_setting('app.is_platform_admin', true), '') = 'on'
$$;
CREATE OR REPLACE FUNCTION public.baseline_is_system() RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(current_setting('app.rls_context', true), '') = 'system'
$$;
"""

TABLES = """
CREATE TABLE IF NOT EXISTS live_samples (
    time timestamptz NOT NULL,
    asset_id uuid NOT NULL,
    metric varchar(128) NOT NULL,
    series_key varchar(160) NOT NULL DEFAULT '',
    value double precision NOT NULL,
    unit varchar(32),
    PRIMARY KEY (time, asset_id, metric, series_key)
);
CREATE TABLE IF NOT EXISTS live_processes (
    time timestamptz NOT NULL,
    asset_id uuid NOT NULL,
    pid integer NOT NULL,
    name varchar(128) NOT NULL,
    cpu_pct double precision,
    mem_pct double precision,
    rss_bytes double precision,
    PRIMARY KEY (time, asset_id, pid, name)
);
CREATE INDEX IF NOT EXISTS ix_live_samples_asset_metric_time
    ON live_samples (asset_id, metric, series_key, time DESC);
CREATE INDEX IF NOT EXISTS ix_live_processes_asset_time
    ON live_processes (asset_id, time DESC);
"""

RETENTION_FUNCTION = """
CREATE OR REPLACE FUNCTION public.baseline_set_live_retention(raw_days integer, rollup_5m_days integer, rollup_1h_days integer)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $fn$
DECLARE
    n integer := 0;
BEGIN
    IF raw_days < 0 OR rollup_5m_days < 0 OR rollup_1h_days < 0 THEN
        RAISE EXCEPTION 'retention days must be 0 or more';
    END IF;
    IF EXISTS (SELECT 1 FROM timescaledb_information.hypertables
               WHERE hypertable_schema = 'public' AND hypertable_name = 'live_samples') THEN
        PERFORM remove_retention_policy('public.live_samples'::regclass, if_exists => TRUE);
        IF raw_days > 0 THEN
            PERFORM add_retention_policy('public.live_samples'::regclass, make_interval(days => raw_days), if_not_exists => TRUE);
        END IF;
        n := n + 1;
    END IF;
    IF EXISTS (SELECT 1 FROM timescaledb_information.hypertables
               WHERE hypertable_schema = 'public' AND hypertable_name = 'live_processes') THEN
        PERFORM remove_retention_policy('public.live_processes'::regclass, if_exists => TRUE);
        IF raw_days > 0 THEN
            PERFORM add_retention_policy('public.live_processes'::regclass, make_interval(days => raw_days), if_not_exists => TRUE);
        END IF;
        n := n + 1;
    END IF;
    IF EXISTS (SELECT 1 FROM timescaledb_information.continuous_aggregates
               WHERE view_schema = 'public' AND view_name = 'live_samples_5m') THEN
        PERFORM remove_retention_policy('public.live_samples_5m'::regclass, if_exists => TRUE);
        IF rollup_5m_days > 0 THEN
            PERFORM add_retention_policy('public.live_samples_5m'::regclass, make_interval(days => rollup_5m_days), if_not_exists => TRUE);
        END IF;
        n := n + 1;
    END IF;
    IF EXISTS (SELECT 1 FROM timescaledb_information.continuous_aggregates
               WHERE view_schema = 'public' AND view_name = 'live_samples_1h') THEN
        PERFORM remove_retention_policy('public.live_samples_1h'::regclass, if_exists => TRUE);
        IF rollup_1h_days > 0 THEN
            PERFORM add_retention_policy('public.live_samples_1h'::regclass, make_interval(days => rollup_1h_days), if_not_exists => TRUE);
        END IF;
        n := n + 1;
    END IF;
    RETURN n;
END
$fn$
"""

HYPERTABLE = """
SELECT create_hypertable('public.live_samples', 'time', chunk_time_interval => INTERVAL '1 day', if_not_exists => TRUE, migrate_data => TRUE);
SELECT create_hypertable('public.live_processes', 'time', chunk_time_interval => INTERVAL '1 day', if_not_exists => TRUE, migrate_data => TRUE);
"""

# Compression is applied after row-level security. TimescaleDB rejects RLS
# on a hypertable that is already compressed.
COMPRESSION = """
ALTER TABLE live_samples SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'asset_id, metric, series_key',
    timescaledb.compress_orderby = 'time DESC'
);
ALTER TABLE live_processes SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'asset_id',
    timescaledb.compress_orderby = 'time DESC'
);
SELECT add_compression_policy('public.live_samples', INTERVAL '1 day', if_not_exists => TRUE);
SELECT add_compression_policy('public.live_processes', INTERVAL '1 day', if_not_exists => TRUE);
"""

CAGG_5M = """
CREATE MATERIALIZED VIEW IF NOT EXISTS live_samples_5m
WITH (timescaledb.continuous) AS
SELECT time_bucket(INTERVAL '5 minutes', time) AS bucket,
       asset_id,
       metric,
       series_key,
       avg(value) AS avg_value,
       min(value) AS min_value,
       max(value) AS max_value,
       count(*) AS sample_count
FROM live_samples
GROUP BY 1, 2, 3, 4
WITH NO DATA
"""

CAGG_1H = """
CREATE MATERIALIZED VIEW IF NOT EXISTS live_samples_1h
WITH (timescaledb.continuous) AS
SELECT time_bucket(INTERVAL '1 hour', time) AS bucket,
       asset_id,
       metric,
       series_key,
       avg(value) AS avg_value,
       min(value) AS min_value,
       max(value) AS max_value,
       count(*) AS sample_count
FROM live_samples
GROUP BY 1, 2, 3, 4
WITH NO DATA
"""

CAGG_POLICIES = """
ALTER MATERIALIZED VIEW live_samples_5m SET (timescaledb.materialized_only = false);
ALTER MATERIALIZED VIEW live_samples_1h SET (timescaledb.materialized_only = false);
SELECT add_continuous_aggregate_policy('public.live_samples_5m',
    start_offset => INTERVAL '1 day', end_offset => INTERVAL '5 minutes',
    schedule_interval => INTERVAL '5 minutes', if_not_exists => TRUE);
SELECT add_continuous_aggregate_policy('public.live_samples_1h',
    start_offset => INTERVAL '7 days', end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour', if_not_exists => TRUE);
"""

SECURE_VIEWS = """
CREATE OR REPLACE VIEW live_samples_5m_v AS
SELECT r.* FROM live_samples_5m r
WHERE public.baseline_is_system()
   OR public.baseline_is_platform_admin()
   OR EXISTS (
        SELECT 1 FROM metric_asset_tenants m
        WHERE m.asset_id = r.asset_id AND m.client_id = public.baseline_current_client()
   );
CREATE OR REPLACE VIEW live_samples_1h_v AS
SELECT r.* FROM live_samples_1h r
WHERE public.baseline_is_system()
   OR public.baseline_is_platform_admin()
   OR EXISTS (
        SELECT 1 FROM metric_asset_tenants m
        WHERE m.asset_id = r.asset_id AND m.client_id = public.baseline_current_client()
   );
"""

LOCKDOWN = ("live_samples_5m", "live_samples_1h")


def choose_resolution(start, end, *, now=None, raw_days: int = LIVE_RAW_DAYS,
                      rollup_5m_days: int = LIVE_5M_DAYS, requested: str | None = None) -> str:
    """Pick raw, 5-minute, or 1-hour samples for a time range.

    Short ranges stay on the raw samples. A range the raw retention can no
    longer cover steps up to the rollup that still holds it.
    """
    from datetime import datetime, timezone

    if end <= start:
        raise ValueError("The end of the range has to be after the start.")
    span = (end - start).total_seconds()
    if requested in ("raw", "5m", "1h"):
        choice = requested
    elif span <= 6 * 3600:
        choice = "raw"
    elif span <= 7 * 86400:
        choice = "5m"
    else:
        choice = "1h"
    moment = now or datetime.now(timezone.utc)
    age = (moment - start).total_seconds()
    if choice == "raw" and raw_days > 0 and age > raw_days * 86400:
        choice = "5m"
    if choice == "5m" and rollup_5m_days > 0 and age > rollup_5m_days * 86400:
        choice = "1h"
    return choice


def _dollar_marker(script: str, index: int) -> str | None:
    """Return a ``$tag$`` marker starting at index, if one is there."""
    if script[index] != "$":
        return None
    end = script.find("$", index + 1)
    if end == -1:
        return None
    tag = script[index + 1:end]
    if not tag.replace("_", "").isalnum() and tag != "":
        return None
    return script[index:end + 1]


def split_sql(script: str) -> list[str]:
    """Split a script on semicolons that are outside dollar-quoted function bodies."""
    parts: list[str] = []
    buf: list[str] = []
    i = 0
    marker: str | None = None
    while i < len(script):
        token = _dollar_marker(script, i)
        if token and (marker is None or token == marker):
            marker = None if token == marker else token
            buf.append(token)
            i += len(token)
            continue
        char = script[i]
        if char == ";" and marker is None:
            statement = "".join(buf).strip()
            if statement:
                parts.append(statement)
            buf = []
        else:
            buf.append(char)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


async def _exec(conn, script: str, params: dict | None = None) -> None:
    from sqlalchemy import text

    statements = split_sql(script)
    for index, statement in enumerate(statements):
        try:
            if params and index == len(statements) - 1:
                await conn.execute(text(statement), params)
            else:
                await conn.execute(text(statement))
        except Exception as exc:
            if "already" not in str(exc).lower():
                raise


async def apply(conn, *, raw_days: int = LIVE_RAW_DAYS, rollup_5m_days: int = LIVE_5M_DAYS,
                rollup_1h_days: int = LIVE_1H_DAYS) -> None:
    """Create the live hypertables. Safe to run more than once.

    Grants are left to the migrate runner, which creates the application
    role after this schema step.
    """
    from sqlalchemy import text

    await conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb"))
    await _exec(conn, FUNCTIONS)
    await _exec(conn, TABLES)
    await _exec(conn, HYPERTABLE)
    await conn.execute(text(CAGG_5M))
    await conn.execute(text(CAGG_1H))
    await _exec(conn, CAGG_POLICIES)
    await _exec(conn, SECURE_VIEWS)
    await _exec(conn, RETENTION_FUNCTION)
    await conn.execute(text(
        "SELECT public.baseline_set_live_retention(:raw, :five, :hour)"
    ), {"raw": int(raw_days), "five": int(rollup_5m_days), "hour": int(rollup_1h_days)})
