"""add superseded alert status

Revision ID: 20261006_01
Revises: 20260910_01
Create Date: 2026-10-06
"""
from alembic import op

revision = "20261006_01"
down_revision = "20260910_01"
branch_labels = None
depends_on = None


def upgrade():
    # Alert status and timeline labels are stored as the Python member name.
    # Add the lowercase form as well so either convention can accept the value.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE alert_status_enum ADD VALUE IF NOT EXISTS 'SUPERSEDED'")
        op.execute("ALTER TYPE alert_status_enum ADD VALUE IF NOT EXISTS 'superseded'")
        op.execute("ALTER TYPE timeline_action_enum ADD VALUE IF NOT EXISTS 'SUPERSEDED'")
        op.execute("ALTER TYPE timeline_action_enum ADD VALUE IF NOT EXISTS 'superseded'")
    op.execute("ALTER TABLE alerts ADD COLUMN IF NOT EXISTS resource_key VARCHAR(255)")
    op.execute("ALTER TABLE alerts ADD COLUMN IF NOT EXISTS superseded_by_upload_id UUID")


def downgrade():
    op.execute("ALTER TABLE alerts DROP COLUMN IF EXISTS superseded_by_upload_id")
    op.execute("ALTER TABLE alerts DROP COLUMN IF EXISTS resource_key")
