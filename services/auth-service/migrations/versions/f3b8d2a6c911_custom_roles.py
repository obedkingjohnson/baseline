"""custom roles with granular permissions (FR-U-005)

Revision ID: f3b8d2a6c911
Revises: e5a1c0d9b2f7
Create Date: 2026-10-13 12:00:00.000000

"""
from alembic import op

revision = 'f3b8d2a6c911'
down_revision = 'e5a1c0d9b2f7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS custom_roles (
            id UUID PRIMARY KEY,
            client_id UUID NULL,
            name VARCHAR(80) NOT NULL,
            description TEXT NULL,
            permissions VARCHAR(40)[] NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_custom_roles_client_name UNIQUE NULLS NOT DISTINCT (client_id, name)
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_custom_roles_client_id ON custom_roles (client_id)")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS custom_role_id UUID NULL "
               "REFERENCES custom_roles(id) ON DELETE SET NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS custom_role_id")
    op.execute("DROP TABLE IF EXISTS custom_roles")
