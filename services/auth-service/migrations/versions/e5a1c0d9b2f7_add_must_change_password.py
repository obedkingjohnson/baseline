"""add must_change_password to users

The User model used this column but no migration created it, so a database
built only from migrations failed on the first login query.

Revision ID: e5a1c0d9b2f7
Revises: c7e9f21b4a01
Create Date: 2026-10-13 00:00:00.000000

"""
from alembic import op

revision = 'e5a1c0d9b2f7'
down_revision = 'c7e9f21b4a01'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing accounts already chose their passwords, so they default to False.
    op.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password "
        "BOOLEAN NOT NULL DEFAULT FALSE"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS must_change_password")
