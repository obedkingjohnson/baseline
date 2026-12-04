-- =============================================================================
-- 09-retention.sql
-- Baseline: data retention (NFR-7.2-4: 13 months of full-resolution
-- raw metrics). Idempotent: safe to run on a fresh database (as an init
-- script) and on an existing deployment (manually, see README "Retention").
--
--   psql -U baseline_admin -d postgres -f timescaledb/init-scripts/09-retention.sql
-- =============================================================================
\set ON_ERROR_STOP on
\c baseline_metrics

-- Raw readings written by analytics-service (no cross-database FK: assets
-- live in baseline_metadata).
CREATE TABLE IF NOT EXISTS public.metric_readings (
    time        TIMESTAMPTZ      NOT NULL,
    asset_id    UUID             NOT NULL,
    metric_name VARCHAR(32)      NOT NULL,
    value       DOUBLE PRECISION NOT NULL,
    unit        TEXT,
    PRIMARY KEY (time, asset_id, metric_name)
);
CREATE INDEX IF NOT EXISTS ix_metric_readings_asset_metric_time
    ON public.metric_readings (asset_id, metric_name, time);
SELECT create_hypertable('public.metric_readings', 'time',
                         chunk_time_interval => INTERVAL '1 day', if_not_exists => TRUE);
ALTER TABLE public.metric_readings OWNER TO baseline_admin;

-- Replace any older (90-day) policy with 13 months on every raw table. This is
-- only the starting value: analytics-migrate and analytics-service then keep
-- the raw policy equal to Settings > Security > Data retention (health_days).
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['metrics', 'metric_readings'] LOOP
        IF EXISTS (SELECT 1 FROM timescaledb_information.hypertables WHERE hypertable_name = t) THEN
            PERFORM remove_retention_policy(format('public.%I', t)::regclass, if_exists => TRUE);
            PERFORM add_retention_policy(format('public.%I', t)::regclass, INTERVAL '395 days');
            RAISE NOTICE 'Retention for % set to 395 days', t;
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM timescaledb_information.hypertables WHERE hypertable_name = 'metric_aggregates') THEN
        PERFORM remove_retention_policy('public.metric_aggregates', if_exists => TRUE);
        PERFORM add_retention_policy('public.metric_aggregates', INTERVAL '1095 days');
    END IF;
END $$;
