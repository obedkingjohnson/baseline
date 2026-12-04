"""add default audit log partition

Revision ID: c7e9f21b4a01
Revises: a1b2c3d4e5f6
Create Date: 2026-08-27 10:40:00.000000
"""
from alembic import op

revision = "c7e9f21b4a01"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The initial schema created audit_logs as RANGE-partitioned but created no
    # child partition. A DEFAULT partition keeps audit inserts working for all
    # timestamps until/if monthly partitions are introduced later.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_logs_default
        PARTITION OF audit_logs DEFAULT
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS audit_logs_default")
