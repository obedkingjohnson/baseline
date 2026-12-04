-- =============================================================================
-- 02-enable-timescale.sql
-- Baseline  -  Enable TimescaleDB Extension and Schemas
-- =============================================================================
-- Connects to both databases to enable TimescaleDB and create schemas.
-- =============================================================================

\set ON_ERROR_STOP on

-- ============================================================================
-- DATABASE: baseline_metadata
-- ============================================================================
\c baseline_metadata;

-- ---------------------------------------------------------------------------
-- Enable the TimescaleDB extension
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        CREATE EXTENSION timescaledb;
        RAISE NOTICE 'TimescaleDB extension enabled in baseline_metadata';
    ELSE
        RAISE NOTICE 'TimescaleDB extension already enabled in baseline_metadata';
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- Create schemas
-- ---------------------------------------------------------------------------
-- public: default schema for application tables
CREATE SCHEMA IF NOT EXISTS public;

-- audit: dedicated schema for audit-related objects
CREATE SCHEMA IF NOT EXISTS audit;

COMMENT ON SCHEMA public IS 'Default schema for Baseline application tables';
COMMENT ON SCHEMA audit IS 'Schema for audit logging and compliance objects';

-- Set proper ownership
ALTER SCHEMA public OWNER TO baseline_admin;
ALTER SCHEMA audit OWNER TO baseline_admin;

-- Grant usage
GRANT ALL ON SCHEMA public TO baseline_admin;
GRANT ALL ON SCHEMA audit TO baseline_admin;

-- ============================================================================
-- DATABASE: baseline_metrics
-- ============================================================================
\c baseline_metrics;

-- ---------------------------------------------------------------------------
-- Enable the TimescaleDB extension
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

-- ---------------------------------------------------------------------------
-- Create schemas
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS public;
CREATE SCHEMA IF NOT EXISTS audit;

COMMENT ON SCHEMA public IS 'Default schema for Baseline metrics tables';
COMMENT ON SCHEMA audit IS 'Schema for metrics-related audit objects';

ALTER SCHEMA public OWNER TO baseline_admin;
ALTER SCHEMA audit OWNER TO baseline_admin;

GRANT ALL ON SCHEMA public TO baseline_admin;
GRANT ALL ON SCHEMA audit TO baseline_admin;

-- Return to metadata database for subsequent scripts
\c baseline_metadata;

SELECT 'TimescaleDB extension and schemas created successfully' AS status;
