"""platform settings (security/retention policy), API keys, password age

Revision ID: a9d4e2c7b310
Revises: b4c5d6e7f801
Create Date: 2026-10-14 02:00:00.000000

"""
from alembic import op

revision = 'a9d4e2c7b310'
down_revision = 'b4c5d6e7f801'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Platform-wide settings (no tenant column, so no RLS): password policy,
    # session timeout, API key policy, retention. Written only by
    # auth-service platform-admin endpoints; read by any service.
    op.execute("""
        CREATE TABLE IF NOT EXISTS platform_settings (
            key VARCHAR(100) PRIMARY KEY,
            value JSONB NOT NULL,
            updated_by UUID NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE IF NOT EXISTS api_keys (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            client_id UUID NULL,
            name VARCHAR(100) NOT NULL,
            prefix VARCHAR(16) NOT NULL,
            key_hash VARCHAR(64) NOT NULL UNIQUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_used_at TIMESTAMPTZ NULL,
            expires_at TIMESTAMPTZ NULL,
            revoked_at TIMESTAMPTZ NULL
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_api_keys_user_id ON api_keys (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_api_keys_client_id ON api_keys (client_id)")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ NULL")
    op.execute("UPDATE users SET password_changed_at = COALESCE(updated_at, created_at) "
               "WHERE password_changed_at IS NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS password_changed_at")
    op.execute("DROP TABLE IF EXISTS api_keys")
    op.execute("DROP TABLE IF EXISTS platform_settings")
