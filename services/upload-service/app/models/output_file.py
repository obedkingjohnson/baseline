"""
Output file analysis tracking model.
Links uploaded diagnostic files to assets and stores parsed metrics.
"""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from services.shared.models.base import Base


class OutputFileAnalysis(Base):
    """Tracks the analysis state of each uploaded diagnostic output file."""
    __tablename__ = "output_file_analyses"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    upload_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("upload_records.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True,
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True,
    )
    os_type: Mapped[str] = mapped_column(sa.String(20), nullable=False, default="")
    parser_used: Mapped[str] = mapped_column(sa.String(50), nullable=False, default="")
    parsed_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    overall_health_score: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    overall_status: Mapped[str] = mapped_column(sa.String(20), nullable=False, default="unknown")
    health_checks: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    raw_sections: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # collector_archive (tar.gz JSON) or raw_command_output (Appendix A text).
    # Existing rows stay collector_archive via the server default.
    input_kind: Mapped[str] = mapped_column(
        sa.String(32), nullable=False, default="collector_archive", server_default="collector_archive",
    )
    status: Mapped[str] = mapped_column(sa.String(20), nullable=False, default="pending")
    error_message: Mapped[str] = mapped_column(sa.Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )
    started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)