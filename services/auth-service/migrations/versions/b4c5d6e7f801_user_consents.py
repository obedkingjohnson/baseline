"""consent ledger (GDPR Art. 6/7)

Revision ID: b4c5d6e7f801
Revises: f3b8d2a6c911
"""
from alembic import op

revision = 'b4c5d6e7f801'
down_revision = 'f3b8d2a6c911'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS user_consents (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            client_id UUID NULL,
            purpose VARCHAR(40) NOT NULL,
            granted BOOLEAN NOT NULL,
            policy_version VARCHAR(20) NOT NULL,
            source VARCHAR(20) NOT NULL DEFAULT 'web',
            recorded_by UUID NULL,
            ip_address VARCHAR(45) NULL,
            user_agent TEXT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_consents_user_purpose_time"
               " ON user_consents (user_id, purpose, created_at DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_consents_client ON user_consents (client_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS user_consents")
