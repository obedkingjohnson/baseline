-- =============================================================================
-- 08-metrics-tables.sql
-- Baseline  -  Time-Series Tables (baseline_metrics database)
-- =============================================================================
-- Creates hypertables for time-series metrics storage:
--   1. metrics           -  raw time-series data (1-day chunks)
--   2. metric_aggregates  -  pre-computed rollups (7-day chunks)
-- =============================================================================

\set ON_ERROR_STOP on

-- ============================================================================
-- DATABASE: baseline_metrics
-- ============================================================================
\c baseline_metrics;

-- ---------------------------------------------------------------------------
-- Enable the TimescaleDB extension (idempotent)
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        CREATE EXTENSION timescaledb;
        RAISE NOTICE 'TimescaleDB extension enabled in baseline_metrics';
    ELSE
        RAISE NOTICE 'TimescaleDB extension already enabled in baseline_metrics';
    END IF;
END $$;

-- ============================================================================
-- TABLE: metrics
-- Raw time-series metric data ingested from monitored assets.
-- Chunked by day for efficient time-range queries and retention management.
-- ============================================================================

-- Drop and recreate as regular table first (hypertable conversion happens after)
CREATE TABLE IF NOT EXISTS public.metrics (
    time          TIMESTAMPTZ NOT NULL,
    asset_id      UUID NOT NULL,
    metric_name   TEXT NOT NULL,
    value         DOUBLE PRECISION NOT NULL,
    unit          TEXT,
    
    -- Ensure metric_name values are valid
    CONSTRAINT metrics_metric_name_check CHECK (
        metric_name IN ('cpu', 'memory', 'disk', 'network', 'services', 
                        'cpu_usage', 'memory_usage', 'disk_usage', 
                        'network_in', 'network_out', 'load_average',
                        'process_count', 'swap_usage')
    )
);

COMMENT ON TABLE public.metrics IS 'Raw time-series metrics from monitored assets';
COMMENT ON COLUMN public.metrics.time IS 'Timestamp when the metric was collected (UTC)';
COMMENT ON COLUMN public.metrics.asset_id IS 'Reference to assets.id in baseline_metadata';
COMMENT ON COLUMN public.metrics.metric_name IS 'Name of the metric being recorded';
COMMENT ON COLUMN public.metrics.value IS 'Numeric value of the measurement';
COMMENT ON COLUMN public.metrics.unit IS 'Unit of measurement (%, bytes, MB, count, etc.)';

ALTER TABLE public.metrics OWNER TO baseline_admin;

-- ---------------------------------------------------------------------------
-- Convert to hypertable with 1-day chunk interval
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    -- Check if the table is already a hypertable
    IF NOT EXISTS (
        SELECT 1 FROM timescaledb_information.hypertables
        WHERE hypertable_name = 'metrics'
    ) THEN
        PERFORM create_hypertable(
            'public.metrics',
            'time',
            chunk_time_interval => INTERVAL '1 day',
            if_not_exists => TRUE
        );
        RAISE NOTICE 'Created metrics hypertable with 1-day chunks';
    ELSE
        RAISE NOTICE 'metrics is already a hypertable';
    END IF;
END $$;

-- ============================================================================
-- TABLE: metric_aggregates
-- Pre-computed rollup data for fast dashboard queries.
-- Aggregated per (asset, metric) over time buckets.
-- Chunked by week since aggregation reduces data volume significantly.
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.metric_aggregates (
    time          TIMESTAMPTZ NOT NULL,
    asset_id      UUID NOT NULL,
    metric_name   TEXT NOT NULL,
    avg_value     DOUBLE PRECISION NOT NULL,
    min_value     DOUBLE PRECISION NOT NULL,
    max_value     DOUBLE PRECISION NOT NULL,
    count         INTEGER NOT NULL,
    
    CONSTRAINT metric_aggregates_metric_name_check CHECK (
        metric_name IN ('cpu', 'memory', 'disk', 'network', 'services',
                        'cpu_usage', 'memory_usage', 'disk_usage',
                        'network_in', 'network_out', 'load_average',
                        'process_count', 'swap_usage')
    )
);

COMMENT ON TABLE public.metric_aggregates IS 'Pre-computed metric aggregates per asset and time bucket';
COMMENT ON COLUMN public.metric_aggregates.avg_value IS 'Average value over the time bucket';
COMMENT ON COLUMN public.metric_aggregates.min_value IS 'Minimum value over the time bucket';
COMMENT ON COLUMN public.metric_aggregates.max_value IS 'Maximum value over the time bucket';
COMMENT ON COLUMN public.metric_aggregates.count IS 'Number of raw data points in the bucket';

ALTER TABLE public.metric_aggregates OWNER TO baseline_admin;

-- ---------------------------------------------------------------------------
-- Convert to hypertable with 7-day chunk interval
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM timescaledb_information.hypertables
        WHERE hypertable_name = 'metric_aggregates'
    ) THEN
        PERFORM create_hypertable(
            'public.metric_aggregates',
            'time',
            chunk_time_interval => INTERVAL '7 days',
            if_not_exists => TRUE
        );
        RAISE NOTICE 'Created metric_aggregates hypertable with 7-day chunks';
    ELSE
        RAISE NOTICE 'metric_aggregates is already a hypertable';
    END IF;
END $$;

-- ============================================================================
-- INDEXES
-- ============================================================================

-- Composite index for per-asset time-series queries (dashboard trend lines)
CREATE INDEX IF NOT EXISTS idx_metrics_asset_time 
    ON public.metrics (asset_id, time DESC);

-- Composite index for metric-type time-series queries (cross-asset analysis)
CREATE INDEX IF NOT EXISTS idx_metrics_name_time 
    ON public.metrics (metric_name, time DESC);

-- Additional: single asset + metric combination (specific metric for one asset)
CREATE INDEX IF NOT EXISTS idx_metrics_asset_name_time 
    ON public.metrics (asset_id, metric_name, time DESC);

-- Aggregates: per-asset time series for dashboard rollups
CREATE INDEX IF NOT EXISTS idx_aggregates_asset_time 
    ON public.metric_aggregates (asset_id, time DESC);

-- Aggregates: metric type + time for cross-asset aggregate queries
CREATE INDEX IF NOT EXISTS idx_aggregates_name_time 
    ON public.metric_aggregates (metric_name, time DESC);

-- ============================================================================
-- CONTINUOUS AGGREGATE (optional optimization)
-- ============================================================================
-- Pre-computes hourly aggregates from raw metrics.
-- Refresh policy adds ~1 hour of latency but dramatically speeds up queries.
-- ============================================================================

DO $$
BEGIN
    -- Check if continuous aggregate already exists
    IF NOT EXISTS (
        SELECT 1 FROM timescaledb_information.continuous_aggregates
        WHERE view_name = 'metrics_hourly'
    ) THEN
        -- Create the continuous aggregate
        CREATE MATERIALIZED VIEW public.metrics_hourly
        WITH (timescaledb.continuous) AS
        SELECT 
            time_bucket('1 hour', time) AS bucket,
            asset_id,
            metric_name,
            AVG(value) AS avg_value,
            MIN(value) AS min_value,
            MAX(value) AS max_value,
            COUNT(*) AS count
        FROM public.metrics
        GROUP BY bucket, asset_id, metric_name
        WITH NO DATA;
        
        RAISE NOTICE 'Created metrics_hourly continuous aggregate';
    ELSE
        RAISE NOTICE 'metrics_hourly continuous aggregate already exists';
    END IF;
END $$;

-- ============================================================================
-- RETENTION POLICY
-- ============================================================================
-- Automatically drop raw metrics older than 90 days.
-- Aggregates are kept longer for historical analysis.
-- ============================================================================

DO $$
BEGIN
    -- Add retention policy for raw metrics (13 months, NFR-7.2-4)
    IF EXISTS (
        SELECT 1 FROM timescaledb_information.hypertables
        WHERE hypertable_name = 'metrics'
    ) AND NOT EXISTS (
        SELECT 1 FROM timescaledb_information.jobs
        WHERE hypertable_name = 'metrics' AND proc_name = 'policy_retention'
    ) THEN
        PERFORM add_retention_policy('public.metrics', INTERVAL '395 days');
        RAISE NOTICE 'Added 13-month (395-day) retention policy for metrics';
    END IF;
    
    -- Add retention policy for aggregates (3 years)
    IF EXISTS (
        SELECT 1 FROM timescaledb_information.hypertables
        WHERE hypertable_name = 'metric_aggregates'
    ) AND NOT EXISTS (
        SELECT 1 FROM timescaledb_information.jobs
        WHERE hypertable_name = 'metric_aggregates' AND proc_name = 'policy_retention'
    ) THEN
        PERFORM add_retention_policy('public.metric_aggregates', INTERVAL '1095 days');
        RAISE NOTICE 'Added 3-year retention policy for metric_aggregates';
    END IF;
END $$;

-- ============================================================================
-- GRANTS
-- ============================================================================

GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO baseline_admin;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO baseline_admin;

-- Grant on continuous aggregate if created
GRANT ALL PRIVILEGES ON public.metrics_hourly TO baseline_admin;

SELECT 'Metrics tables and hypertables created successfully' AS status;
