"""Router for Asset endpoints including bulk ops and health-score proxy."""

from __future__ import annotations

from typing import Optional

import httpx

from services.shared.internal_auth import internal_headers
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.database import get_db
from app.schemas.asset import (
    AssetCreate,
    AssetHealthResponse,
    AssetListFilters,
    AssetListResponse,
    AssetResponse,
    AssetUpdate,
    BulkOperationRequest,
)
from app.services import asset_service as svc
from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from services.shared.utils.exceptions import ExternalServiceError
from services.shared.utils.pagination import PaginationParams
from services.shared.utils.audit_client import emit_audit_event

router = APIRouter(prefix="/assets", tags=["assets"])

get_current_user, require_roles, require_client_scope, effective_client_filter = (
    make_auth_dependencies(app_settings)
)

PLATFORM_ADMIN = "PLATFORM_ADMIN"
CLIENT_ADMIN = "CLIENT_ADMIN"
OPERATOR = "OPERATOR"

# Add/delete an asset: platform/client admins, plus Operator (who is
# allowed to manage assets like an admin, just not create/delete clients
# themselves). Viewer and Auditor may only view.
write_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN, OPERATOR)
delete_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN)


async def _check_asset_access(asset, current_user: CurrentUser):
    """Assets have no client_id in the URL, so per-asset endpoints fetch
    the row first and compare its tenant_id against the caller's scope."""
    if current_user.is_unrestricted:
        return
    if str(asset.tenant_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this asset.",
        )


async def _ensure_writable(db: AsyncSession, tenant_id) -> None:
    """A deactivated client (retention period) is read-only."""
    if tenant_id:
        from app.services.client_service import ensure_client_writable

        await ensure_client_writable(db, str(tenant_id))


async def _purge_asset_evidence(asset_id: str) -> None:
    """Remove uploads, analyses and alerts owned by another service first.

    This is intentionally performed before deleting the core asset row so a
    temporary upload-service failure cannot create orphaned health evidence.
    """
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.delete(
                f"{app_settings.upload_service_url}/api/v1/upload/by-asset/{asset_id}",
                headers=internal_headers(app_settings),
            )
        if response.status_code not in (200, 204):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Asset data cleanup failed; the asset was not deleted. Please retry.",
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Asset data cleanup service is unavailable; the asset was not deleted.",
        ) from exc


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------
@router.get(
    "/",
    response_model=AssetListResponse,
    summary="List assets",
    description="Return a paginated, filterable list of assets.",
)
async def list_assets(
        request: Request,
        db: AsyncSession = Depends(get_db),
        pagination: PaginationParams = Depends(),
        client_id: Optional[str] = Query(None),
        system_group_id: Optional[str] = Query(None),
        status: Optional[str] = Query(None),
        system_type: Optional[str] = Query(None),
        os_version: Optional[str] = Query(None),
        health_score_min: Optional[float] = Query(None, ge=0.0, le=100.0),
        health_score_max: Optional[float] = Query(None, ge=0.0, le=100.0),
        search: Optional[str] = Query(None),
        current_user: CurrentUser = Depends(get_current_user),
):
    scoped_client_id = effective_client_filter(current_user, client_id)

    filters = AssetListFilters(
        client_id=scoped_client_id,
        system_group_id=system_group_id,
        status=status,  # type: ignore[arg-type]
        system_type=system_type,  # type: ignore[arg-type]
        os_version=os_version,
        health_score_min=health_score_min,
        health_score_max=health_score_max,
        search=search,
    )
    # A client in its retention period is left out unless asked for by id.
    result = await svc.list_assets(db, pagination, filters,
                                   exclude_deactivated_clients=not scoped_client_id)
    return AssetListResponse(
        items=[AssetResponse.model_validate(a) for a in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
    )


@router.post(
    "/",
    response_model=AssetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create asset",
    description="Register a new asset in the system.",
)
async def create_asset(
        request: Request,
        data: AssetCreate,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    # A restricted operator can only register assets under their own
    # client. tenant_id is optional on the schema, so if they didn't
    # specify one, fill it in automatically rather than reject  - 
    # matches "operator can add assets like an admin" without making
    # them manually re-select the one client they're scoped to.
    if not current_user.is_unrestricted:
        if data.tenant_id is None:
            data.tenant_id = current_user.client_id  # type: ignore[assignment]
        elif str(data.tenant_id) != current_user.client_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only add assets under your assigned client.",
            )
    elif data.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="tenant_id is required when a platform administrator adds an asset.",
        )
    await _ensure_writable(db, data.tenant_id)
    asset = await svc.create_asset(db, data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create", resource_type="asset", resource_id=str(asset.id), tenant_id=str(asset.tenant_id) if asset.tenant_id else None, details={"client_id": str(asset.tenant_id) if asset.tenant_id else None, "hostname": asset.hostname, "changes": data.model_dump(exclude_unset=True)})
    return AssetResponse.model_validate(asset)


@router.get(
    "/{asset_id}",
    response_model=AssetResponse,
    summary="Get asset",
    description="Fetch a single asset by UUID.",
)
async def get_asset(
        asset_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(get_current_user),
):
    asset = await svc.get_asset_by_id(db, asset_id)
    await _check_asset_access(asset, current_user)
    response = AssetResponse.model_validate(asset)
    if not response.ip_address:
        response.ip_address = await _ip_from_latest_capture(db, asset_id)
    return response


def _as_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, (str, bytes)):
        import json
        try:
            loaded = json.loads(value)
        except ValueError:
            return {}
        return loaded if isinstance(loaded, dict) else {}
    return {}


async def _ip_from_latest_capture(db: AsyncSession, asset_id: str) -> str | None:
    """IP address from the asset's most recently generated stored capture.

    Uploads analysed before IP extraction did not write ``assets.ip_address``.
    Reading the stored capture here means an existing asset shows its IP
    without a new upload or a reassess.
    """
    try:
        async with db.begin_nested():
            rows = (await db.execute(text(
                """SELECT parsed_metrics, raw_sections
                   FROM output_file_analyses
                   WHERE asset_id = CAST(:id AS uuid) AND status = 'completed'
                   ORDER BY completed_at DESC NULLS LAST LIMIT 5"""
            ), {"id": asset_id})).mappings().all()
    except Exception:
        return None
    from services.shared.assessment.ip_address import format_ip_addresses, ip_addresses_from

    for row in rows:
        parsed = _as_dict(row["parsed_metrics"])
        stored = parsed.get("ip_address")
        if isinstance(stored, str) and stored.strip():
            return stored.strip()
        sections = _as_dict(row["raw_sections"])
        collection = sections.get("collection")
        if isinstance(collection, str) and collection.strip():
            found = format_ip_addresses(ip_addresses_from(collection))
            if found:
                return found
    return None


@router.put(
    "/{asset_id}",
    response_model=AssetResponse,
    summary="Update asset",
    description="Update an asset's fields.",
)
async def update_asset(
        asset_id: str,
        request: Request,
        data: AssetUpdate,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    existing = await svc.get_asset_by_id(db, asset_id)
    await _check_asset_access(existing, current_user)
    await _ensure_writable(db, existing.tenant_id)
    changes = data.model_dump(exclude_unset=True)
    if "assessment_inputs" in changes and current_user.role != PLATFORM_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only a platform admin can edit site inputs.")
    asset = await svc.update_asset(db, asset_id, data)
    # Score refresh commits the session and expires this ORM instance.
    # Read the fields the audit event needs before that commit.
    tenant_id = str(asset.tenant_id) if asset.tenant_id else None
    hostname = asset.hostname
    if "assessment_inputs" in changes or "vios_partner_id" in changes:
        from app.routers.assessment_settings import refresh_asset_scores
        await refresh_asset_scores(db, asset_id)
        asset = await svc.get_asset_by_id(db, asset_id)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update", resource_type="asset", resource_id=asset_id, tenant_id=tenant_id, details={"client_id": tenant_id, "hostname": hostname, "changes": data.model_dump(exclude_unset=True)})
    return AssetResponse.model_validate(asset)


@router.post("/{asset_id}/reassess", summary="Reassess stored captures")
async def reassess_asset(
        asset_id: str,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    """Regrade every stored raw capture with the current rulebook, site inputs and exclusions."""
    if current_user.role != PLATFORM_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only a platform admin can reassess an asset.")
    existing = await svc.get_asset_by_id(db, asset_id)
    await _check_asset_access(existing, current_user)
    from app.routers.assessment_settings import rescore_asset_captures
    from sqlalchemy import text
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{app_settings.upload_service_url}/api/v1/analysis/by-asset/{asset_id}/reassess-stored",
                headers=internal_headers(app_settings),
            )
        if response.status_code == 200:
            body = response.json()
            if not body.get("rescored"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This asset only has a JSON archive, so there is no raw capture to reassess.",
                )
            return body
    except HTTPException:
        raise
    except Exception:
        pass
    count = await rescore_asset_captures(db, asset_id)
    if count == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This asset only has a JSON archive, so there is no raw capture to reassess.",
        )
    latest = (await db.execute(text(
        """SELECT overall_health_score, overall_status,
                  parsed_metrics->'assessment'->>'host_grade' AS grade
           FROM output_file_analyses
           WHERE asset_id = :id AND status = 'completed'
           ORDER BY completed_at DESC NULLS LAST LIMIT 1"""
    ), {"id": asset_id})).mappings().first()
    return {
        "rescored": count,
        "score": None if latest is None else latest["overall_health_score"],
        "status": None if latest is None else latest["overall_status"],
        "grade": None if latest is None else latest["grade"],
    }


@router.delete(
    "/{asset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete asset",
    description="Hard-delete an asset.",
)
async def delete_asset(
        asset_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(delete_access),
):
    # Delete is admin-only (see delete_access above)  -  Auditor and Operator
    # cannot delete assets, matching the "only admins can delete" rule.
    existing = await svc.get_asset_by_id(db, asset_id)
    await _check_asset_access(existing, current_user)
    await _ensure_writable(db, existing.tenant_id)
    await _purge_asset_evidence(asset_id)
    await svc.delete_asset(db, asset_id)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="delete", resource_type="asset", resource_id=asset_id, tenant_id=str(existing.tenant_id) if existing.tenant_id else None, details={"client_id": str(existing.tenant_id) if existing.tenant_id else None, "hostname": existing.hostname})


# ---------------------------------------------------------------------------
# Bulk operations
# ---------------------------------------------------------------------------
@router.post(
    "/bulk",
    summary="Bulk asset operation",
    description="Bulk update status or delete multiple assets.",
)
async def bulk_operation(
        request: Request,
        body: BulkOperationRequest,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(delete_access),
):
    # Bulk includes delete, so this is gated the same as single delete
    # (admin-only). If bulk ever needs to support restricted status
    # updates for non-admins, split this into separate update/delete
    # endpoints with different gates rather than loosening this one.
    if body.operation == "delete":
        # Purge cross-service evidence for every requested asset before the
        # core rows are removed. If any purge fails, no core deletion starts.
        for asset_id in body.asset_ids:
            await _purge_asset_evidence(asset_id)
    result = await svc.bulk_operation(db, body)
    return result


# ---------------------------------------------------------------------------
# Health-score proxy to analytics-service
# ---------------------------------------------------------------------------
@router.get(
    "/{asset_id}/health",
    response_model=AssetHealthResponse,
    summary="Asset health scores",
    description="Fetch health scores for an asset from the analytics-service.",
)
async def get_asset_health(
        asset_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(get_current_user),
):
    """Proxy call to analytics-service for computed health metrics."""
    asset = await svc.get_asset_by_id(db, asset_id)
    await _check_asset_access(asset, current_user)

    url = f"{app_settings.analytics_service_url}/api/v1/health/assets/{asset_id}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            # Forward the caller's own token: analytics-service enforces
            # the same user and tenant checks on this route.
            auth = request.headers.get("authorization")
            resp = await client.get(url, headers={"Authorization": auth} if auth else {})
            resp.raise_for_status()
            data = resp.json()
            return AssetHealthResponse(**data)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return AssetHealthResponse(
                asset_id=asset_id,
                health_score=0.0,
                status="unknown",
            )
        raise ExternalServiceError(
            service="analytics-service",
            detail=f"HTTP {exc.response.status_code}: {exc.response.text}",
        ) from exc
    except httpx.RequestError as exc:
        raise ExternalServiceError(
            service="analytics-service", detail=str(exc)
        ) from exc