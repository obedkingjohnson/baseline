"""Member invites by email.

Revision ID: c1d2e3f4a5b6
Revises: a9d4e2c7b310
Create Date: 2026-12-04 12:00:00.000000

"""
from alembic import op

revision = "c1d2e3f4a5b6"
down_revision = "a9d4e2c7b310"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS member_invites (
            id UUID PRIMARY KEY,
            email VARCHAR(320) NOT NULL,
            role VARCHAR(64) NOT NULL,
            client_id UUID NULL,
            token_hash VARCHAR(128) NOT NULL,
            invited_by UUID NULL,
            expires_at TIMESTAMPTZ NOT NULL,
            accepted_at TIMESTAMPTZ NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_member_invites_email ON member_invites (email)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_member_invites_token ON member_invites (token_hash)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS member_invites")
