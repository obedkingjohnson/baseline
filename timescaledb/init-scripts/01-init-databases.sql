-- =============================================================================
-- 01-init-databases.sql
-- Baseline  -  Database Initialization
-- =============================================================================
-- Creates the two application databases:
--   1. baseline_metadata  -  relational data (users, clients, assets, etc.)
--   2. baseline_metrics  -  time-series metrics data
-- =============================================================================

\set ON_ERROR_STOP on

-- ---------------------------------------------------------------------------
-- Create baseline_metadata database (owned by baseline_admin)
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'baseline_metadata') THEN
        CREATE DATABASE baseline_metadata
            WITH
            OWNER = baseline_admin
            ENCODING = 'UTF8'
            LC_COLLATE = 'en_US.utf8'
            LC_CTYPE = 'en_US.utf8'
            TEMPLATE = template0;
        RAISE NOTICE 'Database baseline_metadata created';
    ELSE
        RAISE NOTICE 'Database baseline_metadata already exists, skipping creation';
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- Create baseline_metrics database (owned by baseline_admin)
-- ---------------------------------------------------------------------------
-- CREATE DATABASE cannot run inside a DO block or function, so the
-- conditional create uses psql's \gexec instead.
SELECT 'CREATE DATABASE baseline_metrics WITH OWNER = baseline_admin ENCODING = ''UTF8'' LC_COLLATE = ''en_US.utf8'' LC_CTYPE = ''en_US.utf8'' TEMPLATE = template0'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'baseline_metrics')\gexec

-- ---------------------------------------------------------------------------
-- Grant all privileges on both databases to baseline_admin
-- ---------------------------------------------------------------------------
GRANT ALL PRIVILEGES ON DATABASE baseline_metadata TO baseline_admin;
GRANT ALL PRIVILEGES ON DATABASE baseline_metrics TO baseline_admin;

-- Grant connect privileges for other potential roles
GRANT CONNECT ON DATABASE baseline_metadata TO baseline_admin;
GRANT CONNECT ON DATABASE baseline_metrics TO baseline_admin;

-- ---------------------------------------------------------------------------
-- Create hstore extension in baseline_metadata (for key-value storage)
-- ---------------------------------------------------------------------------
\c baseline_metadata;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'hstore') THEN
        CREATE EXTENSION hstore;
        RAISE NOTICE 'hstore extension created in baseline_metadata';
    ELSE
        RAISE NOTICE 'hstore extension already exists in baseline_metadata';
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- Create hstore extension in baseline_metrics
-- ---------------------------------------------------------------------------
\c baseline_metrics;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'hstore') THEN
        CREATE EXTENSION hstore;
        RAISE NOTICE 'hstore extension created in baseline_metrics';
    ELSE
        RAISE NOTICE 'hstore extension already exists in baseline_metrics';
    END IF;
END $$;

\c baseline_metadata;

-- ---------------------------------------------------------------------------
-- Create UUID extension (pgcrypto provides gen_random_uuid())
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pgcrypto') THEN
        CREATE EXTENSION pgcrypto;
        RAISE NOTICE 'pgcrypto extension created in baseline_metadata';
    END IF;
END $$;

-- Also in metrics database
\c baseline_metrics;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pgcrypto') THEN
        CREATE EXTENSION pgcrypto;
        RAISE NOTICE 'pgcrypto extension created in baseline_metrics';
    END IF;
END $$;

\c baseline_metadata;

SELECT 'Database initialization complete' AS status;
