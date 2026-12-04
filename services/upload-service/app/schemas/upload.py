"""Pydantic schemas for upload API."""

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator, ConfigDict

from services.shared.utils.pagination import PaginatedResponse
from app.models.upload import UploadStatus


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class FileType(str, Enum):
    """Supported file types."""
    JSON = "json"
    XML = "xml"
    CSV = "csv"
    TXT = "txt"


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class UploadListFilters(BaseModel):
    """Query parameters for listing uploads."""
    status: UploadStatus | None = Field(None, description="Filter by processing status")
    client_id: str | None = Field(None, description="Filter by client ID")
    filename: str | None = Field(None, description="Search by original filename")
    date_from: datetime | None = Field(None, description="Filter from date (ISO 8601)")
    date_to: datetime | None = Field(None, description="Filter to date (ISO 8601)")
    uploaded_by: uuid.UUID | None = Field(None, description="Filter by uploader")

    @field_validator("date_from", "date_to", mode="before")
    @classmethod
    def parse_datetime(cls, v):
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v


class UploadStatusUpdate(BaseModel):
    """Request body for manual status update (admin)."""
    status: UploadStatus
    error_message: str | None = None


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class DetectedMetadata(BaseModel):
    """Metadata extracted from filename pattern."""
    client_id: str | None = Field(None, description="Detected client identifier")
    system_id: str | None = Field(None, description="Detected system identifier")
    timestamp: datetime | None = Field(None, description="Detected timestamp")
    file_extension: str | None = Field(None, description="File extension")
    pattern_matched: bool = Field(False, description="Whether filename matched expected pattern")


class FileValidationResult(BaseModel):
    """Result of file validation checks."""
    is_valid: bool
    content_type: str
    filename: str
    detected_type: FileType | None = None
    file_size: int = 0
    errors: list[str] = Field(default_factory=list)


class ProcessingResult(BaseModel):
    """Result of background processing."""
    upload_id: uuid.UUID
    status: UploadStatus
    records_processed: int = 0
    metrics_extracted: int = 0
    errors: list[str] = Field(default_factory=list)
    processing_time_ms: float | None = None


class UploadResponse(BaseModel):
    """Response returned after a successful file upload."""
    upload_id: uuid.UUID = Field(..., description="Unique upload identifier")
    status: UploadStatus = Field(..., description="Current processing status")
    checksum: str = Field(..., description="MD5 checksum of uploaded file")
    detected_metadata: DetectedMetadata = Field(..., description="Metadata extracted from filename")
    file_size: int = Field(..., description="Uploaded file size in bytes")
    original_name: str = Field(..., description="Original filename")
    content_type: str = Field(..., description="Detected MIME type")
    minio_path: str | None = Field(None, description="Storage path in MinIO")
    created_at: datetime = Field(..., description="Upload timestamp")
    model_config = {"from_attributes": True}


class UploadStatusResponse(BaseModel):
    """Response for upload status check."""
    upload_id: uuid.UUID
    status: UploadStatus
    original_name: str
    file_size: int
    checksum: str
    content_type: str
    client_id: str | None = None
    asset_id: str | None = None
    detected_timestamp: datetime | None = None
    error_message: str | None = None
    minio_path: str | None = None
    uploaded_by: uuid.UUID | None = None
    created_at: datetime
    processed_at: datetime | None = None
    model_config = {"from_attributes": True}


class UploadListItem(BaseModel):
    """Single item in paginated upload list."""
    upload_id: uuid.UUID
    original_name: str
    file_size: int
    status: UploadStatus
    content_type: str
    client_id: str | None = None
    asset_id: str | None = None
    checksum: str
    uploaded_by: uuid.UUID | None = None
    uploaded_by_email: str | None = None
    created_at: datetime
    processed_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class UploadListResponse(PaginatedResponse):
    """Paginated list of uploads."""
    items: list[UploadListItem]
    model_config = {"from_attributes": True}


class PresignedUrlResponse(BaseModel):
    """Response containing a presigned download URL."""
    upload_id: uuid.UUID
    download_url: str
    expires_in_seconds: int