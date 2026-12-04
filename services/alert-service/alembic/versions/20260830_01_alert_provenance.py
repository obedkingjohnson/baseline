"""add alert provenance and metric evidence fields

Revision ID: 20260830_01
Revises:
Create Date: 2026-08-30
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20260830_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("alerts", sa.Column("source_upload_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("alerts", sa.Column("source_analysis_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("alerts", sa.Column("source_filename", sa.String(length=255), nullable=True))
    op.add_column("alerts", sa.Column("category_key", sa.String(length=100), nullable=True))
    op.add_column("alerts", sa.Column("metric_key", sa.String(length=140), nullable=True))
    op.add_column("alerts", sa.Column("metric_value", sa.Float(), nullable=True))
    op.add_column("alerts", sa.Column("metric_unit", sa.String(length=40), nullable=True))
    op.add_column("alerts", sa.Column("metric_score", sa.Float(), nullable=True))
    op.add_column("alerts", sa.Column("threshold_warning", sa.Float(), nullable=True))
    op.add_column("alerts", sa.Column("threshold_critical", sa.Float(), nullable=True))
    op.add_column("alerts", sa.Column("threshold_direction", sa.String(length=16), nullable=True))
    op.create_index("ix_alerts_source_upload_id", "alerts", ["source_upload_id"])
    op.create_index("ix_alerts_source_analysis_id", "alerts", ["source_analysis_id"])
    op.create_index("ix_alerts_category_key", "alerts", ["category_key"])
    op.create_index("ix_alerts_metric_key", "alerts", ["metric_key"])


def downgrade():
    for idx in ["ix_alerts_metric_key", "ix_alerts_category_key", "ix_alerts_source_analysis_id", "ix_alerts_source_upload_id"]:
        op.drop_index(idx, table_name="alerts")
    for col in ["threshold_direction","threshold_critical","threshold_warning","metric_score","metric_unit","metric_value","metric_key","category_key","source_filename","source_analysis_id","source_upload_id"]:
        op.drop_column("alerts", col)
