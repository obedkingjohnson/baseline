"""replace alert 'healthy' severity usage with 'informational'

Revision ID: 20260910_01
Revises: 20260830_01
Create Date: 2026-09-10
"""
from alembic import op

revision = "20260910_01"
down_revision = "20260830_01"
branch_labels = None
depends_on = None


def upgrade():
    # PostgreSQL enum labels cannot be removed cheaply. Add the new label,
    # migrate every stored row, and stop exposing/writing the legacy label.
    # Keeping the unused 'healthy' label in the DB enum is harmless and makes
    # this migration safe for a live service.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE severity_enum ADD VALUE IF NOT EXISTS 'informational'")
        op.execute("ALTER TYPE policy_severity_enum ADD VALUE IF NOT EXISTS 'informational'")
    op.execute("UPDATE alerts SET severity = 'informational' WHERE severity::text = 'healthy'")
    op.execute("UPDATE alert_policies SET severity_filter = 'informational' WHERE severity_filter::text = 'healthy'")


def downgrade():
    # The legacy label remains in the enum, so data can be converted back.
    op.execute("UPDATE alerts SET severity = 'healthy' WHERE severity::text = 'informational'")
    op.execute("UPDATE alert_policies SET severity_filter = 'healthy' WHERE severity_filter::text = 'informational'")
