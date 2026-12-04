"""Router for Script endpoints including MinIO upload / download."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile, status, HTTPException
from fastapi.responses import StreamingResponse
from minio import Minio
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.database import get_db
from app.schemas.script import (
    ScriptCreate,
    ScriptListResponse,
    ScriptResponse,
    ScriptUpdate,
)
from app.services.script_service import ScriptService
from services.shared.utils.exceptions import ValidationError
from services.shared.utils.pagination import PaginationParams
from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from services.shared.utils.audit_client import emit_audit_event

router = APIRouter(prefix="/scripts", tags=["scripts"])
get_current_user, require_roles, require_client_scope, effective_client_filter = make_auth_dependencies(app_settings)
PLATFORM_ADMIN = "PLATFORM_ADMIN"
CLIENT_ADMIN = "CLIENT_ADMIN"
OPERATOR = "OPERATOR"
write_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN, OPERATOR)
delete_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN)

# Collection scripts are text the client runs on its own hosts; binaries are refused.
# The Script Repository uploads a .zip package (the UI accepts only .zip), so zip
# is allowed and its contents are checked by _validate_zip_package().
ALLOWED_SCRIPT_EXTENSIONS = {"zip", "ps1", "psm1", "sh", "bash", "py", "bat", "cmd", "vbs", "pl", "txt"}
MAX_SCRIPT_BYTES = 25 * 1024 * 1024  # matches "max 25MB" in the upload modal
MAX_ZIP_ENTRIES = 5000
MAX_ZIP_UNCOMPRESSED_BYTES = 250 * 1024 * 1024  # zip bomb guard
# Compiled executables and installers are refused inside a script package.
BLOCKED_ZIP_MEMBER_EXTENSIONS = {
    "exe", "dll", "so", "dylib", "msi", "msp", "com", "scr", "sys", "jar", "apk", "dmg", "app",
}
ZIP_MAGIC = (b"PK\x03\x04", b"PK\x05\x06")
# Browsers report zip files differently (Safari/Chrome on macOS: application/zip,
# Windows: application/x-zip-compressed, some: application/octet-stream or none).
# The content type is therefore not trusted; the file's magic bytes decide.


def _validate_zip_package(file_data: bytes) -> None:
    """Refuse anything that is not a sound, safe zip archive."""
    import io
    import zipfile

    if not file_data.startswith(ZIP_MAGIC):
        raise ValidationError("The file is not a valid .zip archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(file_data)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ValidationError("The .zip archive contains too many files.")
            if sum(i.file_size for i in infos) > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ValidationError("The .zip archive is too large when extracted.")
            for info in infos:
                member = info.filename.replace("\\", "/")
                if info.flag_bits & 0x1:
                    raise ValidationError("Password protected .zip archives are not supported.")
                if member.startswith("/") or ":" in member.split("/", 1)[0] or ".." in member.split("/"):
                    raise ValidationError(f"Unsafe path inside the .zip archive: {info.filename}")
                if info.is_dir():
                    continue
                base = member.rsplit("/", 1)[-1]
                ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
                if ext in BLOCKED_ZIP_MEMBER_EXTENSIONS:
                    raise ValidationError(
                        f"Executable files are not allowed inside a script package: {info.filename}")
            bad = zf.testzip()
            if bad is not None:
                raise ValidationError(f"The .zip archive is corrupt ({bad}).")
    except zipfile.BadZipFile as exc:
        raise ValidationError("The file is not a valid .zip archive.") from exc


def _check_script_scope(script, current_user: CurrentUser, *, allow_shared: bool = False) -> None:
    """Tenant check. A script with no client is assigned to All Clients:
    every client may read and download it (allow_shared), but only a
    platform administrator may change or deprecate it."""
    if current_user.is_unrestricted:
        return
    if allow_shared and script.client_id is None:
        return
    if not current_user.client_id or str(script.client_id or "") != str(current_user.client_id):
        raise HTTPException(status_code=403, detail="You do not have access to this client's script.")



# ---------------------------------------------------------------------------
# MinIO client factory (singleton-style per request)
# ---------------------------------------------------------------------------
def get_minio_client() -> Minio:
    """Create a MinIO client from service settings."""
    return Minio(
        endpoint=app_settings.minio_endpoint,
        access_key=app_settings.minio_root_user,
        secret_key=app_settings.minio_root_password,
        secure=app_settings.minio_use_ssl,
    )


def get_script_service(
        db: AsyncSession = Depends(get_db),
) -> ScriptService:
    """Factory to inject ScriptService with MinIO client into routes."""
    return ScriptService(
        session=db,
        minio_client=get_minio_client(),
        bucket=app_settings.minio_bucket_scripts,
    )


# ---------------------------------------------------------------------------
# CRUD endpoints
# ---------------------------------------------------------------------------
@router.get(
    "/",
    response_model=ScriptListResponse,
    summary="List scripts",
    description="Return a paginated, filterable list of scripts.",
)
async def list_scripts(
        request: Request,
        service: ScriptService = Depends(get_script_service),
        pagination: PaginationParams = Depends(),
        client_id: Optional[str] = Query(None),
        system_type: Optional[str] = Query(None),
        is_active: Optional[bool] = Query(None),
        current_user: CurrentUser = Depends(get_current_user),
):
    client_id = effective_client_filter(current_user, client_id)
    result = await service.list_scripts(
        pagination=pagination,
        client_id=client_id,
        system_type=system_type,
        is_active=is_active,
        # Client users also see scripts assigned to All Clients (no client).
        include_shared=not current_user.is_unrestricted,
    )
    return ScriptListResponse(
        items=[ScriptResponse.model_validate(s) for s in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
    )


@router.post(
    "/",
    response_model=ScriptResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload script",
    description="Upload a script file to MinIO and store its metadata.",
)
async def upload_script(
        request: Request,
        name: str = Query(..., min_length=1, max_length=255, description="Script name"),
        version: str = Query("1.0.0", max_length=32, description="Script version"),
        system_type: Optional[str] = Query(None, max_length=64, description="Target OS type"),
        system_version: Optional[str] = Query(None, max_length=128, description="Target OS/platform version"),
        description: Optional[str] = Query(None, max_length=2000, description="Script description"),
        client_id: Optional[str] = Query(None, description="Associated client UUID"),
        file: UploadFile = File(..., description="Script file to upload"),
        service: ScriptService = Depends(get_script_service),
        current_user: CurrentUser = Depends(write_access),
):
    """Handle multipart upload: persist file to MinIO, then save metadata.

    client_id "all" (or none) from a platform administrator means the script
    is assigned to All Clients and is stored with no client, the same way a
    user assigned to All Clients has no client_id.
    """
    if client_id in ("", "all", "ALL", "All Clients"):
        client_id = None if current_user.is_unrestricted else client_id
    if not current_user.is_unrestricted:
        if not current_user.client_id:
            raise HTTPException(status_code=403, detail="No client has been assigned to this account.")
        if client_id in (None, "", "all"):
            client_id = current_user.client_id
        elif str(client_id) != str(current_user.client_id):
            raise HTTPException(status_code=403, detail="You can only upload scripts for your assigned client.")

    file_data = await file.read(MAX_SCRIPT_BYTES + 1)
    if not file_data:
        raise ValidationError("Uploaded file is empty")
    if len(file_data) > MAX_SCRIPT_BYTES:
        raise ValidationError("The script file is larger than 25 MB.")

    extension = "txt"
    if file.filename and "." in file.filename:
        extension = file.filename.rsplit(".", 1)[-1].lower()

    if extension not in ALLOWED_SCRIPT_EXTENSIONS:
        raise ValidationError(
            "Unsupported script type. Allowed: " + ", ".join(sorted(ALLOWED_SCRIPT_EXTENSIONS)))

    content_type = file.content_type or "text/plain"
    if extension == "zip":
        _validate_zip_package(file_data)
        content_type = "application/zip"

    object_name = service.generate_minio_path(name, version, extension)
    await service.upload_file(
        file_data=file_data,
        object_name=object_name,
        content_type=content_type,
    )

    checksum = ScriptService.compute_checksum(file_data)

    create_data = ScriptCreate(
        name=name,
        version=version,
        system_type=system_type,
        system_version=system_version,
        description=description,
        client_id=client_id,
        minio_path=object_name,
        checksum=checksum,
    )

    script = await service.create_script(data=create_data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create", resource_type="script", resource_id=str(script.id), tenant_id=str(script.client_id) if script.client_id else None, details={"client_id": str(script.client_id) if script.client_id else None, "name": script.name, "version": script.version})
    return ScriptResponse.model_validate(script)


@router.get(
    "/{script_id}",
    response_model=ScriptResponse,
    summary="Get script",
    description="Fetch script metadata by UUID.",
)
async def get_script(
        script_id: str,
        request: Request,
        service: ScriptService = Depends(get_script_service),
        current_user: CurrentUser = Depends(get_current_user),
):
    script = await service.get_script(script_id)
    _check_script_scope(script, current_user, allow_shared=True)
    return ScriptResponse.model_validate(script)


@router.get(
    "/{script_id}/download",
    summary="Download script",
    description="Stream the script file directly through this service.",
)
async def download_script(
        script_id: str,
        request: Request,
        service: ScriptService = Depends(get_script_service),
        current_user: CurrentUser = Depends(get_current_user),
):
    """Stream the script's raw file bytes.

    Previously returned a presigned MinIO URL, but nginx and MinIO sit on
    separate Docker networks (baseline-public vs. internal-only
    baseline-internal)  -  the browser could never actually reach
    minio:9000, and the frontend was blob-ing the JSON response body
    itself, downloading it as a fake "file". Streaming the bytes directly
    through this service (same fix as reports.py's download endpoint)
    avoids both problems.
    """
    script = await service.get_script(script_id)
    _check_script_scope(script, current_user, allow_shared=True)
    bucket, _, object_name = script.minio_path.partition("/")
    data, content_type = service.download_file(bucket, object_name)

    # Derive the real extension from the stored object key rather than
    # assuming .txt  -  object_name already has it baked in (see
    # generate_minio_path()), and hardcoding .txt here would silently
    # corrupt the filename for any non-.txt upload (e.g. .zip).
    extension = "txt"
    if "." in object_name:
        extension = object_name.rsplit(".", 1)[-1]

    filename = script.name or "script"
    if not filename.lower().endswith(f".{extension}"):
        filename = f"{filename}.{extension}"

    return StreamingResponse(
        iter([data]),
        media_type=content_type or "text/plain",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.put(
    "/{script_id}",
    response_model=ScriptResponse,
    summary="Update script",
    description="Update script metadata.",
)
async def update_script(
        script_id: str,
        request: Request,
        data: ScriptUpdate,
        service: ScriptService = Depends(get_script_service),
        current_user: CurrentUser = Depends(write_access),
):
    existing = await service.get_script(script_id)
    _check_script_scope(existing, current_user)
    script = await service.update_script(script_id, data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update", resource_type="script", resource_id=script_id, tenant_id=str(script.client_id) if script.client_id else None, details={"client_id": str(script.client_id) if script.client_id else None, "name": script.name, "version": script.version})
    return ScriptResponse.model_validate(script)


@router.delete(
    "/{script_id}",
    response_model=ScriptResponse,
    summary="Deprecate script",
    description="Soft-deprecate a script by setting is_active=False.",
)
async def deprecate_script(
        script_id: str,
        request: Request,
        service: ScriptService = Depends(get_script_service),
        current_user: CurrentUser = Depends(delete_access),
):
    existing = await service.get_script(script_id)
    _check_script_scope(existing, current_user)
    script = await service.deprecate_script(script_id)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="delete", resource_type="script", resource_id=script_id, tenant_id=str(script.client_id) if script.client_id else None, details={"client_id": str(script.client_id) if script.client_id else None, "name": script.name, "version": script.version})
    return ScriptResponse.model_validate(script)