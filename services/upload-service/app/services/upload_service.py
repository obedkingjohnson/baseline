"""Upload business logic: validation, checksums, metadata extraction, processing."""

import hashlib
import json
import os
import re
import uuid
import time
from datetime import datetime, UTC
from typing import Any

from dateutil import parser as dateutil_parser
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.upload import UploadRecord, UploadStatus
from app.schemas.upload import (
    FileValidationResult,
    FileType,
    ProcessingResult,
)
from app.services.minio_client import get_minio_client, MinioClientError
from services.shared.utils.exceptions import NotFoundError, ValidationError

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

FILENAME_PATTERN = re.compile(
    r"^(?P<client_id>[A-Za-z0-9_-]+)"
    r"_(?P<system_id>[A-Za-z0-9_-]+)"
    r"_(?P<timestamp>\d{8}_\d{6}|\d{14}|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})"
    r"\.(?P<ext>[a-zA-Z0-9]+)$"
)

ALLOWED_CONTENT_TYPE_MAP: dict[str, FileType] = {
    "application/json": FileType.JSON,
    "text/xml": FileType.XML,
    "application/xml": FileType.XML,
    "text/csv": FileType.CSV,
    "text/plain": FileType.TXT,
}

ALLOWED_EXTENSION_MAP: dict[str, FileType] = {
    ".json": FileType.JSON,
    ".xml": FileType.XML,
    ".csv": FileType.CSV,
    ".txt": FileType.TXT,
}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_file_type(content_type: str, filename: str) -> FileValidationResult:
    """Validate that the uploaded file has an allowed type and extension.

    Returns a ``FileValidationResult`` describing the outcome.
    """
    errors: list[str] = []
    detected_type: FileType | None = None

    # Check content type
    ct_lower = content_type.lower().strip()
    detected_type = ALLOWED_CONTENT_TYPE_MAP.get(ct_lower)
    if detected_type is None:
        errors.append(
            f"Content type '{content_type}' is not supported. "
            f"Allowed: {', '.join(settings.allowed_content_types)}"
        )

    # Check file extension
    _, ext = os.path.splitext(filename.lower())
    ext_type = ALLOWED_EXTENSION_MAP.get(ext)
    if ext_type is None:
        errors.append(
            f"Extension '{ext}' is not supported. "
            f"Allowed: {', '.join(settings.allowed_extensions)}"
        )

    # Cross-check: content type and extension must agree if both present
    if detected_type and ext_type and detected_type != ext_type:
        errors.append(
            f"Content type '{content_type}' does not match extension '{ext}'."
        )

    is_valid = len(errors) == 0
    if is_valid and detected_type is None:
        detected_type = ext_type

    return FileValidationResult(
        is_valid=is_valid,
        content_type=content_type,
        filename=filename,
        detected_type=detected_type,
        errors=errors,
    )


# ---------------------------------------------------------------------------
# Checksum
# ---------------------------------------------------------------------------

def calculate_checksum(file_data: bytes) -> str:
    """Compute the MD5 hex digest of *file_data*.

    Args:
        file_data: Raw file contents.

    Returns:
        32-character lowercase hex string.
    """
    return hashlib.md5(file_data).hexdigest()


# ---------------------------------------------------------------------------
# Duplicate detection
# ---------------------------------------------------------------------------

async def detect_duplicate(session: AsyncSession, checksum: str, client_id: str | None = None) -> bool:
    """Return ``True`` if this client already has an upload with the same checksum.

    Only considers non-failed records to avoid re-blocking retries. Scoped
    by client so the check never reveals another tenant's files.
    """
    conditions = [UploadRecord.checksum == checksum, UploadRecord.status != UploadStatus.FAILED]
    if client_id:
        conditions.append(UploadRecord.client_id == client_id)
    else:
        conditions.append(UploadRecord.client_id.is_(None))
    stmt = select(UploadRecord.id).where(and_(*conditions)).limit(1)
    result = await session.execute(stmt)
    return result.first() is not None


# ---------------------------------------------------------------------------
# Metadata extraction
# ---------------------------------------------------------------------------

def _parse_timestamp(ts_str: str) -> datetime | None:
    """Attempt to parse a timestamp string in various formats."""
    formats = [
        "%Y%m%d_%H%M%S",
        "%Y%m%d%H%M%S",
        "%Y-%m-%dT%H:%M:%S",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(ts_str, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    # Fallback to dateutil
    try:
        dt = dateutil_parser.parse(ts_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except (ValueError, TypeError):
        return None


def extract_metadata(filename: str) -> dict[str, Any]:
    """Extract structured metadata from the filename.

    Expected pattern: ``{client_id}_{system_id}_{timestamp}.{ext}``

    Returns a dict with keys: ``client_id``, ``system_id``, ``timestamp``,
    ``file_extension``, ``pattern_matched``.
    """
    basename = os.path.basename(filename)
    _, ext = os.path.splitext(basename)
    ext = ext.lstrip(".").lower()

    match = FILENAME_PATTERN.match(basename)
    if not match:
        return {
            "client_id": None,
            "system_id": None,
            "timestamp": None,
            "file_extension": ext if ext else None,
            "pattern_matched": False,
        }

    groups = match.groupdict()
    ts_str = groups.get("timestamp", "")
    parsed_ts = _parse_timestamp(ts_str) if ts_str else None

    return {
        "client_id": groups.get("client_id"),
        "system_id": groups.get("system_id"),
        "timestamp": parsed_ts,
        "file_extension": groups.get("ext"),
        "pattern_matched": True,
    }


# ---------------------------------------------------------------------------
# MinIO streaming upload
# ---------------------------------------------------------------------------

def stream_to_minio(
    file_data: bytes,
    bucket: str,
    object_name: str,
    content_type: str = "application/octet-stream",
) -> str:
    """Upload *file_data* to MinIO and return the resulting path.

    Args:
        file_data: Complete file contents in memory.
        bucket: Target MinIO bucket.
        object_name: Destination path in the bucket.
        content_type: MIME type of the file.

    Returns:
        The full MinIO path ``bucket/object_name``.
    """
    client = get_minio_client()
    try:
        path = client.upload_file(
            file_data=file_data,
            object_name=object_name,
            bucket_name=bucket,
            content_type=content_type,
        )
    except MinioClientError:
        raise
    return path


# ---------------------------------------------------------------------------
# Background processing (parse content, store metrics, trigger health eval)
# ---------------------------------------------------------------------------

async def process_upload(
    session: AsyncSession,
    upload_id: uuid.UUID,
) -> ProcessingResult:
    """Process an uploaded file: parse its contents, extract metrics, and trigger downstream evaluation.

    Args:
        session: Async SQLAlchemy session.
        upload_id: UUID of the upload record to process.

    Returns:
        ``ProcessingResult`` summarising the outcome.
    """
    start_time = time.perf_counter()
    errors: list[str] = []
    records_processed = 0
    metrics_extracted = 0

    # Fetch the record
    record = await session.get(UploadRecord, upload_id)
    if record is None:
        raise NotFoundError(f"Upload record {upload_id} not found")

    # Mark as processing
    record.status = UploadStatus.PROCESSING
    await session.commit()

    try:
        # Download from MinIO
        client = get_minio_client()
        if record.minio_path:
            bucket_obj, _, object_name = record.minio_path.partition("/")
            file_bytes = client.download_file(
                object_name=object_name,
                bucket_name=bucket_obj,
            )
        else:
            raise ValidationError("Upload record has no MinIO path")

        content_type = record.content_type.lower()

        if content_type in ("application/json",):
            records_processed, metrics_extracted = _parse_json_content(
                file_bytes, record
            )
        elif content_type in ("text/xml", "application/xml"):
            records_processed, metrics_extracted = _parse_xml_content(
                file_bytes, record
            )
        elif content_type in ("text/csv",):
            records_processed, metrics_extracted = _parse_csv_content(
                file_bytes, record
            )
        elif content_type in ("text/plain",):
            records_processed, metrics_extracted = _parse_text_content(
                file_bytes, record
            )
        else:
            raise ValidationError(f"Unsupported content type for parsing: {content_type}")

        # Mark as completed
        record.status = UploadStatus.COMPLETED
        record.processed_at = datetime.now(UTC)
        await session.commit()

    except Exception as exc:
        record.status = UploadStatus.FAILED
        record.error_message = str(exc)
        record.processed_at = datetime.now(UTC)
        await session.commit()
        errors.append(str(exc))

    elapsed = (time.perf_counter() - start_time) * 1000

    return ProcessingResult(
        upload_id=upload_id,
        status=record.status,
        records_processed=records_processed,
        metrics_extracted=metrics_extracted,
        errors=errors,
        processing_time_ms=round(elapsed, 2),
    )


# ---------------------------------------------------------------------------
# Content parsers (stubs  -  extend as needed)
# ---------------------------------------------------------------------------

def _parse_json_content(file_bytes: bytes, record: UploadRecord) -> tuple[int, int]:
    """Parse JSON upload: extract metrics and health data points.

    Returns (records_processed, metrics_extracted).
    """
    try:
        data = json.loads(file_bytes.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValidationError(f"Invalid JSON content: {exc}")

    records_processed = 0
    metrics_extracted = 0

    # Support both single object and array of records
    records = data if isinstance(data, list) else [data]

    for item in records:
        records_processed += 1
        # Count top-level metric keys as extracted metrics
        if isinstance(item, dict):
            metrics_extracted += len(
                [k for k in item.keys() if k not in ("metadata", "client_id", "system_id", "timestamp")]
            )

    # Store a summary in metadata_json
    existing_meta = record.metadata_json or {}
    existing_meta["parsed_summary"] = {
        "record_count": records_processed,
        "metric_count": metrics_extracted,
        "parser": "json",
    }
    record.metadata_json = existing_meta

    return records_processed, metrics_extracted


def _parse_xml_content(file_bytes: bytes, record: UploadRecord) -> tuple[int, int]:
    """Parse XML upload: extract metrics from XML elements.

    Returns (records_processed, metrics_extracted).
    """
    try:
        content = file_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"Invalid XML encoding: {exc}")

    records_processed = 1
    # Rough metric count: count distinct XML element tags at leaf level
    # This is a simplified heuristic
    tag_pattern = re.compile(r"<([A-Za-z_][A-Za-z0-9_]*)>[^<]+</\1>")
    matches = tag_pattern.findall(content)
    metrics_extracted = len(set(matches))

    existing_meta = record.metadata_json or {}
    existing_meta["parsed_summary"] = {
        "record_count": records_processed,
        "metric_count": metrics_extracted,
        "parser": "xml",
    }
    record.metadata_json = existing_meta

    return records_processed, metrics_extracted


def _parse_csv_content(file_bytes: bytes, record: UploadRecord) -> tuple[int, int]:
    """Parse CSV upload: count rows and columns as metrics.

    Returns (records_processed, metrics_extracted).
    """
    try:
        text = file_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"Invalid CSV encoding: {exc}")

    lines = [line for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return 0, 0

    # Assume first line is header
    header = lines[0].split(",")
    data_rows = lines[1:]
    records_processed = len(data_rows)
    metrics_extracted = records_processed * len(header)

    existing_meta = record.metadata_json or {}
    existing_meta["parsed_summary"] = {
        "record_count": records_processed,
        "column_count": len(header),
        "metric_count": metrics_extracted,
        "parser": "csv",
        "columns": [c.strip().strip('"').strip("'") for c in header],
    }
    record.metadata_json = existing_meta

    return records_processed, metrics_extracted


def _parse_text_content(file_bytes: bytes, record: UploadRecord) -> tuple[int, int]:
    """Parse plain-text upload: count lines and key-value pairs.

    Returns (records_processed, metrics_extracted).
    """
    try:
        text = file_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"Invalid text encoding: {exc}")

    lines = [line for line in text.strip().splitlines() if line.strip()]
    records_processed = len(lines)

    # Count key=value or key: value patterns as metrics
    kv_pattern = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_\s]*)\s*[=:]\s*(.+)")
    metrics_extracted = sum(1 for line in lines if kv_pattern.match(line))

    existing_meta = record.metadata_json or {}
    existing_meta["parsed_summary"] = {
        "line_count": records_processed,
        "metric_count": metrics_extracted,
        "parser": "text",
    }
    record.metadata_json = existing_meta

    return records_processed, metrics_extracted
