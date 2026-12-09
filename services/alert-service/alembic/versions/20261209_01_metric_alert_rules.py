"""metric alert rules, state and silences

Revision ID: 20261209_01
Revises: 20261006_01
Create Date: 2026-12-09
"""
from alembic import op

revision = "20261209_01"
down_revision = "20261006_01"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS metric_alert_rules (
            id UUID PRIMARY KEY,
            name VARCHAR(120) NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            scope VARCHAR(16) NOT NULL,
            client_id UUID NULL,
            asset_id UUID NULL,
            kind VARCHAR(16) NOT NULL,
            metric VARCHAR(128) NOT NULL,
            series_key VARCHAR(160) NOT NULL DEFAULT '',
            operator VARCHAR(8) NOT NULL DEFAULT 'gt',
            threshold DOUBLE PRECISION NULL,
            duration_seconds INTEGER NOT NULL,
            severity VARCHAR(32) NOT NULL,
            channels VARCHAR(20)[] NOT NULL DEFAULT '{}',
            teams_webhook_url VARCHAR(512) NULL,
            slack_webhook_url VARCHAR(512) NULL,
            webhook_url VARCHAR(512) NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS metric_alert_states (
            id UUID PRIMARY KEY,
            rule_id UUID NOT NULL REFERENCES metric_alert_rules(id) ON DELETE CASCADE,
            asset_id UUID NOT NULL,
            client_id UUID NOT NULL,
            series_key VARCHAR(160) NOT NULL DEFAULT '',
            state VARCHAR(16) NOT NULL,
            alert_id UUID NULL,
            last_value DOUBLE PRECISION NULL,
            fired_at TIMESTAMPTZ NOT NULL,
            resolved_at TIMESTAMPTZ NULL,
            acked_at TIMESTAMPTZ NULL,
            acked_by UUID NULL,
            hostname VARCHAR(255) NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS metric_silences (
            id UUID PRIMARY KEY,
            rule_id UUID NULL,
            client_id UUID NULL,
            asset_id UUID NULL,
            starts_at TIMESTAMPTZ NOT NULL,
            ends_at TIMESTAMPTZ NOT NULL,
            reason TEXT NULL,
            created_by UUID NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_metric_alert_rules_client ON metric_alert_rules (client_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_metric_alert_states_client ON metric_alert_states (client_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_metric_alert_states_open ON metric_alert_states (rule_id, asset_id, series_key, state)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_metric_silences_client ON metric_silences (client_id)")


def downgrade():
    op.execute("DROP TABLE IF EXISTS metric_silences")
    op.execute("DROP TABLE IF EXISTS metric_alert_states")
    op.execute("DROP TABLE IF EXISTS metric_alert_rules")
