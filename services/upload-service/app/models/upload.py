"""Upload database models."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import String, BigInteger, Text, DateTime, Index
from sqlalchemy.dialects.postgresql import UUID, JSONB, ENUM
from sqlalchemy.orm import Mapped, mapped_column

from services.shared.models.base import Base, UUIDMixin, TimestampMixin


class UploadStatus(str, enum.Enum):
    """Upload processing lifecycle states."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class UploadRecord(Base, UUIDMixin, TimestampMixin):
    """Record of a file uploaded to the system."""

    __tablename__ = "upload_records"

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)

    # Anchor fields  -  all optional
    client_id: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    system_group_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    asset_id: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)

    detected_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[UploadStatus] = mapped_column(
        ENUM(UploadStatus, name="upload_status_enum", values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=UploadStatus.PENDING,
        index=True,
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    minio_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_upload_records_created_status", "created_at", "status"),
    )

    def __repr__(self) -> str:
        return f"<UploadRecord(id={self.id}, filename='{self.original_name}', status={self.status.value})>"