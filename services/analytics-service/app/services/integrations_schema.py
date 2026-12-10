"""Tables for discovery, synthetic checks and the log search."""

INTEGRATIONS_SQL = """
CREATE TABLE IF NOT EXISTS discovered_hosts (
    id UUID PRIMARY KEY,
    client_id UUID NOT NULL,
    address VARCHAR(64) NOT NULL,
    hostname VARCHAR(255) NULL,
    source VARCHAR(16) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    asset_id UUID NULL,
    services JSONB NOT NULL DEFAULT '[]'::jsonb,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_discovered_host ON discovered_hosts (client_id, address);
CREATE TABLE IF NOT EXISTS synthetic_checks (
    id UUID PRIMARY KEY,
    client_id UUID NOT NULL,
    asset_id UUID NULL,
    name VARCHAR(120) NOT NULL,
    kind VARCHAR(32) NOT NULL,
    target VARCHAR(512) NOT NULL,
    interval_seconds INTEGER NOT NULL DEFAULT 60,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    options JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS check_results (
    id UUID PRIMARY KEY,
    check_id UUID NOT NULL,
    client_id UUID NOT NULL,
    ok BOOLEAN NOT NULL,
    message TEXT NULL,
    latency_ms DOUBLE PRECISION NULL,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_check_results_check ON check_results (check_id, checked_at DESC);
CREATE TABLE IF NOT EXISTS live_logs (
    id BIGSERIAL PRIMARY KEY,
    time TIMESTAMPTZ NOT NULL,
    client_id UUID NOT NULL,
    asset_id UUID NULL,
    source VARCHAR(64) NOT NULL,
    severity VARCHAR(16) NOT NULL DEFAULT 'info',
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_live_logs_search ON live_logs (client_id, time DESC);
"""
