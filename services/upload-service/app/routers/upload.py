"""Upload API router  -  file upload, validation, storage, and retrieval."""

import uuid
from urllib.parse import quote
from datetime import datetime, UTC

import redis.asyncio as redis
from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import select, and_, desc, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import async_session_factory
from app.models.upload import UploadRecord, UploadStatus
from app.schemas.upload import (
    DetectedMetadata,
    PresignedUrlResponse,
    ProcessingResult,
    UploadListItem,
    UploadListResponse,
    UploadResponse,
    UploadStatusResponse,
)
from app.services.minio_client import get_minio_client, MinioClientError
from app.services.upload_service import (
    detect_duplicate,
    extract_metadata,
    process_upload,
    stream_to_minio,
)
from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from services.shared.internal_auth import make_internal_auth
from services.shared.utils.pagination import PaginationParams
from services.shared.utils.audit_client import emit_audit_event

router = APIRouter(prefix="/upload", tags=["upload"])

get_current_user, require_roles, require_client_scope, effective_client_filter = (
    make_auth_dependencies(settings)
)

PLATFORM_ADMIN = "PLATFORM_ADMIN"
CLIENT_ADMIN = "CLIENT_ADMIN"
OPERATOR = "OPERATOR"
AUDITOR = "AUDITOR"

# Viewer cannot download uploaded diagnostic files at all. Auditor can
# view/download (needed for audit review) but never delete.
download_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN, OPERATOR, AUDITOR)
delete_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN)
# Uploading and re-processing change data, so read-only roles are excluded.
_upload_roles = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN, OPERATOR)


async def _check_upload_access(record: UploadRecord, current_user: CurrentUser):
    """Restricted users only see uploads anchored to their own client.
    Unanchored uploads (client_id is None) can only be created by platform
    admins, so they are not visible to tenant-scoped users."""
    if current_user.is_unrestricted:
        return
    if not current_user.client_id or record.client_id != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this file.",
        )


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

async def get_db_session():
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


async def get_redis_client() -> redis.Redis:
    client = redis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db,
        password=settings.redis_password,
        decode_responses=True,
    )
    try:
        yield client
    finally:
        await client.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_object_name(upload_id: uuid.UUID, original_name: str) -> str:
    safe_name = original_name.replace("/", "_").replace("\\", "_")
    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    return f"{timestamp}/{upload_id}/{safe_name}"


async def _publish_upload_event(
        redis_client: redis.Redis,
        upload_id: uuid.UUID,
        status: UploadStatus,
        metadata: dict | None = None,
) -> None:
    import json as _json
    event = {
        "event_type": "upload.created",
        "upload_id": str(upload_id),
        "status": status.value,
        "service": settings.service_name,
        "timestamp": datetime.now(UTC).isoformat(),
        "metadata": metadata or {},
    }
    await redis_client.publish("upload-events", _json.dumps(event))


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/limits", summary="Largest accepted upload and the accepted file types")
async def upload_limits(current_user: CurrentUser = Depends(get_current_user)) -> dict:
    return {
        "max_upload_size_mb": settings.max_upload_size_mb,
        "max_upload_size_bytes": settings.max_upload_size,
        "diagnostic_extensions": [".tar.gz", ".tgz", ""],
        "input_kinds": ["auto", "archive", "raw"],
    }


@router.post(
    "/",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a diagnostic output file",
    description=(
            "Accepts diagnostic output files of any format. Optionally anchored to a client, "
            "business unit, system group, and/or asset."
    ),
)
async def create_upload(
        request: Request,
        file: UploadFile = File(..., description="Diagnostic output file (any format)"),
        db: AsyncSession = Depends(get_db_session),
        redis_client: redis.Redis = Depends(get_redis_client),
        uploaded_by: uuid.UUID | None = Query(None),
        client_id: str | None = Query(None, description="Client UUID to anchor this upload to"),
        business_unit_id: str | None = Query(None, description="Business unit UUID"),
        system_group_id: str | None = Query(None, description="System group UUID"),
        asset_id: str | None = Query(None, description="Asset UUID"),
        input_kind: str = Query("auto", description="auto, archive, or raw command output"),
        current_user: CurrentUser = Depends(_upload_roles),
) -> UploadResponse:
    del uploaded_by  # the uploader is always the authenticated user

    # Tenant scoping: restricted users can only upload for their own
    # client, and an anchored asset must belong to that client.
    if not current_user.is_unrestricted:
        if not current_user.client_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No client has been assigned to this account.")
        if client_id and client_id != current_user.client_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only upload files for your own client.")
        client_id = current_user.client_id
    if asset_id:
        from services.shared.tenancy import asset_tenant_id

        try:
            owner = await asset_tenant_id(db, asset_id)
        except Exception:
            owner = None
        if owner is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
        if client_id and owner != str(client_id):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The asset does not belong to the selected client.")
        if not current_user.is_unrestricted and owner != current_user.client_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this asset.")
        client_id = client_id or owner
    if client_id:
        from services.shared.client_retention import client_is_active

        if not await client_is_active(db, str(client_id)):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="This client is deactivated. Restore it before uploading files.")

    # Accept any filename  -  no extension restriction for diagnostic output files
    filename = file.filename or "unknown"

    # Stream the upload into a spooled temp file (kept in memory up to
    # 8 MB, then on disk) while computing the checksum incrementally, so a
    # large file is never held in memory in full.
    import hashlib
    import tempfile

    digest = hashlib.md5(usedforsecurity=False)
    file_data = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    total_size = 0
    try:
        while True:
            chunk = await file.read(settings.upload_chunk_size)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > settings.max_upload_size:
                file_data.close()
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"File exceeds maximum size of {settings.max_upload_size // (1024*1024)} MB",
                )
            digest.update(chunk)
            file_data.write(chunk)
    finally:
        await file.close()
    file_data.seek(0)

    checksum = digest.hexdigest()

    # Duplicate check (scoped to the client so it never reveals that
    # another tenant uploaded the same file)
    is_duplicate = await detect_duplicate(db, checksum, client_id)
    if is_duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A file with the same checksum already exists.",
        )

    # Extract metadata from filename (pattern matching  -  optional)
    meta = extract_metadata(filename)
    detected_meta = DetectedMetadata(
        client_id=meta.get("client_id"),
        system_id=None,
        timestamp=meta.get("timestamp"),
        file_extension=meta.get("file_extension"),
        pattern_matched=meta.get("pattern_matched", False),
    )

    # Upload to MinIO
    upload_id = uuid.uuid4()
    object_name = _make_object_name(upload_id, filename)
    try:
        minio_path = stream_to_minio(
            file_data=file_data,
            bucket=settings.minio_bucket_name,
            object_name=object_name,
            content_type="text/plain",
        )
    except MinioClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Storage operation failed. Please retry.",
        ) from exc
    finally:
        file_data.close()

    # Create DB record
    record = UploadRecord(
        id=upload_id,
        filename=object_name,
        original_name=filename,
        file_size=total_size,
        checksum=checksum,
        content_type="text/plain",
        client_id=client_id,
        business_unit_id=business_unit_id,
        system_group_id=system_group_id,
        asset_id=asset_id,
        detected_timestamp=detected_meta.timestamp,
        metadata_json={"anchored": bool(client_id or asset_id), "input_kind": input_kind or "auto"},
        status=UploadStatus.PENDING,
        minio_path=minio_path,
        uploaded_by=uuid.UUID(current_user.id),  # never trust a client-supplied uploader
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)

    # Publish Redis event
    await _publish_upload_event(
        redis_client=redis_client,
        upload_id=upload_id,
        status=UploadStatus.PENDING,
        metadata={
            "client_id": client_id,
            "asset_id": asset_id,
            "file_size": total_size,
        },
    )
    await emit_audit_event(request=request, auth_service_url=settings.auth_service_url, action="create", resource_type="diagnostic_upload", resource_id=str(upload_id), tenant_id=client_id, details={"client_id": client_id, "asset_id": asset_id, "filename": filename, "file_size": total_size})

    return UploadResponse(
        upload_id=upload_id,
        status=UploadStatus.PENDING,
        checksum=checksum,
        detected_metadata=detected_meta,
        file_size=total_size,
        original_name=filename,
        content_type="text/plain",
        minio_path=minio_path,
        created_at=record.created_at,
    )


@router.get(
    "/status/{upload_id}",
    response_model=UploadStatusResponse,
    summary="Check upload processing status",
)
async def get_upload_status(
        upload_id: uuid.UUID,
        db: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> UploadStatusResponse:
    record = await db.get(UploadRecord, upload_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Upload {upload_id} not found")
    await _check_upload_access(record, current_user)

    return UploadStatusResponse(
        upload_id=record.id,
        status=record.status,
        original_name=record.original_name,
        file_size=record.file_size,
        checksum=record.checksum,
        content_type=record.content_type,
        client_id=record.client_id,
        asset_id=record.asset_id,
        detected_timestamp=record.detected_timestamp,
        error_message=record.error_message,
        minio_path=None,  # storage layout is internal; downloads go through the API
        uploaded_by=record.uploaded_by,
        created_at=record.created_at,
        processed_at=record.processed_at,
    )


@router.get(
    "/",
    response_model=UploadListResponse,
    summary="List uploads",
)
async def list_uploads(
        pagination: PaginationParams = Depends(),
        db: AsyncSession = Depends(get_db_session),
        client_id: str | None = Query(None),
        asset_id: str | None = Query(None),
        system_group_id: str | None = Query(None),
        business_unit_id: str | None = Query(None),
        status_filter: str | None = Query(None, alias="status"),
        filename: str | None = Query(None),
        current_user: CurrentUser = Depends(get_current_user),
) -> UploadListResponse:
    scoped_client_id = effective_client_filter(current_user, client_id)

    stmt = select(UploadRecord)
    count_stmt = select(func.count()).select_from(UploadRecord)
    conditions = []

    if scoped_client_id:
        conditions.append(UploadRecord.client_id == scoped_client_id)
    if asset_id:
        conditions.append(UploadRecord.asset_id == asset_id)
    if system_group_id:
        conditions.append(UploadRecord.system_group_id == system_group_id)
    if business_unit_id:
        conditions.append(UploadRecord.business_unit_id == business_unit_id)
    if status_filter:
        conditions.append(UploadRecord.status == status_filter)
    if filename:
        conditions.append(UploadRecord.original_name.ilike(f"%{filename}%"))

    if conditions:
        where_clause = and_(*conditions)
        stmt = stmt.where(where_clause)
        count_stmt = count_stmt.where(where_clause)

    stmt = stmt.order_by(desc(UploadRecord.created_at))
    stmt = stmt.offset(pagination.offset).limit(pagination.page_size)

    result = await db.execute(stmt)
    records = result.scalars().all()
    count_result = await db.execute(count_stmt)
    total = count_result.scalar_one()

    uploader_ids = [str(r.uploaded_by) for r in records if r.uploaded_by]
    uploader_emails: dict[str, str] = {}
    if uploader_ids:
        try:
            user_rows = (await db.execute(
                text("SELECT id, email FROM users WHERE id = ANY(CAST(:ids AS uuid[]))"),
                {"ids": uploader_ids},
            )).all()
            uploader_emails = {str(row.id): row.email for row in user_rows}
        except Exception:
            # Upload history remains available even if the auth/user table is
            # temporarily unavailable; the UUID is still returned.
            uploader_emails = {}

    items = [
        UploadListItem(
            upload_id=r.id,
            original_name=r.original_name,
            file_size=r.file_size,
            status=r.status,
            content_type=r.content_type,
            client_id=r.client_id,
            asset_id=r.asset_id,
            checksum=r.checksum,
            uploaded_by=r.uploaded_by,
            uploaded_by_email=uploader_emails.get(str(r.uploaded_by)) if r.uploaded_by else None,
            created_at=r.created_at,
            processed_at=r.processed_at,
        )
        for r in records
    ]

    return UploadListResponse(
        items=items,
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
        pages=(total + pagination.page_size - 1) // pagination.page_size if pagination.page_size > 0 else 0,
    )


@router.delete(
    "/by-asset/{asset_id}",
    summary="Delete all diagnostic evidence for an asset",
    dependencies=[Depends(make_internal_auth(settings))],
)
async def delete_uploads_for_asset(
        asset_id: str,
        db: AsyncSession = Depends(get_db_session),
) -> dict:
    """Internal cross-service cascade used before core-service deletes an asset.

    Asset rows live in core-service while uploads/analyses live here and alerts
    live in alert-service. A database FK cannot span those service boundaries,
    so this endpoint performs the evidence cascade explicitly.
    """
    records = (await db.execute(
        select(UploadRecord).where(UploadRecord.asset_id == asset_id)
    )).scalars().all()

    # Alerts can exist even if an upload was already removed, so clear by asset
    # first rather than relying only on source_upload_id provenance.
    from app.services.alert_bridge import delete_alerts_for_asset
    from app.config import settings as app_settings
    alerts_deleted = await delete_alerts_for_asset(asset_id, settings=app_settings, strict=True)

    storage_deleted = 0
    for record in records:
        if record.minio_path:
            try:
                client = get_minio_client()
                bucket, _, object_name = record.minio_path.partition("/")
                client.delete_file(object_name=object_name, bucket_name=bucket)
                storage_deleted += 1
            except MinioClientError:
                # DB cleanup is authoritative. A storage housekeeping failure
                # should not leave stale analyses attached to a deleted asset.
                pass
        await db.delete(record)

    await db.commit()
    return {
        "asset_id": asset_id,
        "uploads_deleted": len(records),
        "storage_objects_deleted": storage_deleted,
        "alerts_deleted": alerts_deleted,
    }


@router.get(
    "/{upload_id}/download",
    response_model=PresignedUrlResponse,
    summary="Get presigned download URL",
)
async def get_download_url(
        upload_id: uuid.UUID,
        expiry: int = Query(default=3600, ge=60, le=86400),
        db: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(download_access),
) -> PresignedUrlResponse:
    record = await db.get(UploadRecord, upload_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Upload {upload_id} not found")
    await _check_upload_access(record, current_user)
    if not record.minio_path:
        raise HTTPException(status_code=422, detail="Upload has no associated file in storage")

    try:
        client = get_minio_client()
        bucket, _, object_name = record.minio_path.partition("/")
        url = client.get_presigned_url(
            object_name=object_name,
            bucket_name=bucket,
            expiry_seconds=expiry,
            method="GET",
        )
    except MinioClientError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to generate download URL: {exc}")

    return PresignedUrlResponse(upload_id=upload_id, download_url=url, expires_in_seconds=expiry)



@router.post(
    "/{upload_id}/assign",
    summary="Match an upload to an asset",
)
async def assign_upload_asset(
        upload_id: uuid.UUID,
        request: Request,
        asset_id: str = Query(..., description="Asset UUID to attach this upload to"),
        db: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(_upload_roles),
):
    """Attach a file that did not match an asset, including after analysis.

    The analysis row is linked to the same asset and the asset score is
    rewritten from that analysis so client summaries update immediately.
    """
    record = await db.get(UploadRecord, upload_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Upload {upload_id} not found")
    await _check_upload_access(record, current_user)
    from services.shared.tenancy import asset_tenant_id
    try:
        owner = await asset_tenant_id(db, asset_id)
    except Exception:
        owner = None
    if owner is None:
        raise HTTPException(status_code=404, detail="Asset not found.")
    if not current_user.is_unrestricted and owner != current_user.client_id:
        raise HTTPException(status_code=403, detail="You do not have access to this asset.")
    record.asset_id = str(asset_id)
    record.client_id = owner
    from app.models.output_file import OutputFileAnalysis
    from app.services.asset_sync import sync_asset_from_analysis
    analysis = (await db.execute(
        select(OutputFileAnalysis).where(OutputFileAnalysis.upload_id == record.id)
    )).scalar_one_or_none()
    if analysis is not None:
        analysis.asset_id = uuid.UUID(str(asset_id))
        try:
            analysis.tenant_id = uuid.UUID(str(owner))
        except ValueError:
            pass
    await db.commit()
    if analysis is not None and analysis.status == "completed":
        await db.refresh(analysis)
        await sync_asset_from_analysis(db, analysis)
    await emit_audit_event(
        request=request, auth_service_url=settings.auth_service_url, action="update",
        resource_type="diagnostic_upload", resource_id=str(upload_id), tenant_id=owner,
        details={"client_id": owner, "asset_id": str(asset_id), "filename": record.original_name},
    )
    return {"upload_id": str(upload_id), "asset_id": str(asset_id), "client_id": owner, "analysis_linked": analysis is not None}


@router.post(
    "/{upload_id}/process",
    response_model=ProcessingResult,
    summary="Trigger re-processing",
)
async def trigger_processing(
        upload_id: uuid.UUID,
        request: Request,
        db: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(_upload_roles),
) -> ProcessingResult:
    record = await db.get(UploadRecord, upload_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Upload {upload_id} not found")
    await _check_upload_access(record, current_user)

    record.status = UploadStatus.PENDING
    record.error_message = None
    record.processed_at = None
    await db.commit()

    result = await process_upload(db, upload_id)
    await db.refresh(record)
    await emit_audit_event(request=request, auth_service_url=settings.auth_service_url, action="update", resource_type="asset_analysis", resource_id=str(upload_id), tenant_id=record.client_id, details={"client_id": record.client_id, "asset_id": record.asset_id, "filename": record.original_name, "status": record.status.value})
    return result


@router.delete(
    "/{upload_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an upload",
)
async def delete_upload(
        upload_id: uuid.UUID,
        request: Request,
        db: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(delete_access),
) -> None:
    record = await db.get(UploadRecord, upload_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Upload {upload_id} not found")
    await _check_upload_access(record, current_user)

    # Capture asset_id before the record (and its cascade-deleted analysis) is gone
    asset_id = record.asset_id

    # Alerts are claims backed by this diagnostic evidence. Delete those
    # provenance-linked records before deleting the source file itself.
    try:
        from app.services.alert_bridge import delete_alerts_for_upload
        from app.config import settings as app_settings
        await delete_alerts_for_upload(str(record.id), settings=app_settings)
    except Exception:
        # Do not leave the source undeletable because alert-service is briefly
        # unavailable; a later re-analysis/sync will clean provenance.
        pass

    if record.minio_path:
        try:
            client = get_minio_client()
            bucket, _, object_name = record.minio_path.partition("/")
            client.delete_file(object_name=object_name, bucket_name=bucket)
        except MinioClientError:
            pass

    await db.delete(record)
    await db.commit()

    # The deleted upload's analysis (if any) cascade-deletes from
    # output_file_analyses. Re-check what's left for this asset and update
    # its status/health_score/last_check accordingly  -  otherwise the asset
    # row keeps stale data from an analysis that no longer exists.
    if asset_id:
        from app.services.asset_sync import resync_asset_after_deletion
        await resync_asset_after_deletion(db, asset_id)
    await emit_audit_event(request=request, auth_service_url=settings.auth_service_url, action="delete", resource_type="diagnostic_upload", resource_id=str(upload_id), tenant_id=record.client_id, details={"client_id": record.client_id, "asset_id": asset_id, "filename": record.original_name})


@router.get(
    "/{upload_id}/content",
    summary="Stream upload file content directly",
)
async def get_upload_content(
        upload_id: uuid.UUID,
        db: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(download_access),
):
    from fastapi.responses import StreamingResponse
    record = await db.get(UploadRecord, upload_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Upload {upload_id} not found")
    await _check_upload_access(record, current_user)
    if not record.minio_path:
        raise HTTPException(status_code=404, detail="No file associated with this upload")
    try:
        client = get_minio_client()
        bucket, _, object_name = record.minio_path.partition("/")
        file_bytes = client.download_file(object_name=object_name, bucket_name=bucket)
        filename = record.original_name or object_name.split("/")[-1]
        return StreamingResponse(
            iter([file_bytes]),
            media_type="application/octet-stream",
            headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename)},
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to retrieve file: {exc}")


# ---------------------------------------------------------------------------
# Preview endpoint for the "eye icon" view action on AssetDetail.tsx
# ---------------------------------------------------------------------------
# .tar.gz / .tgz archives still return the extracted diagnostic JSON.
# Raw output (aix-snapit, Appendix A, .txt/.log/.out, extensionless files,
# and a plain .json upload) is classified from the stored bytes. Nothing is
# persisted  -  this is a read-only preview, not a re-run of analysis.
@router.get(
    "/{upload_id}/preview",
    summary="Preview an uploaded diagnostic file (archive JSON or raw text)",
)
async def preview_upload_content(
        upload_id: uuid.UUID,
        db: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(download_access),
):
    record = await db.get(UploadRecord, upload_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Upload {upload_id} not found")
    await _check_upload_access(record, current_user)
    if not record.minio_path:
        raise HTTPException(status_code=404, detail="No file associated with this upload")

    try:
        client = get_minio_client()
        bucket, _, object_name = record.minio_path.partition("/")
        raw_bytes = client.download_file(object_name=object_name, bucket_name=bucket)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to retrieve file: {exc}")

    from app.services.json_analysis import preview_stored_bytes, TarGzExtractionError
    try:
        return preview_stored_bytes(raw_bytes)
    except TarGzExtractionError as exc:
        raise HTTPException(status_code=422, detail=f"Could not extract JSON from archive: {exc}")