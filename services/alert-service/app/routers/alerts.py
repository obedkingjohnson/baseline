"""
Alert Service  -  FastAPI Router

Handles the full alert lifecycle and escalation policy management.
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from services.shared.internal_auth import make_internal_auth
from app.database import get_db
from app.schemas.alert import (
    AlertActionRequest,
    AlertCreate,
    ApplyLatestAlerts,
    PromoteLatestAlerts,
    AlertPolicyCreate,
    AlertPolicyResponse,
    AlertPolicyUpdate,
    AlertResponse,
    EscalationResult,
)
from app.services.alert_service import (
    acknowledge_alert,
    apply_latest_alerts,
    create_alert,
    set_collection_stale,
    create_policy,
    delete_policy,
    delete_alerts_by_source_upload,
    delete_alerts_by_asset,
    get_alert,
    get_policy,
    list_alerts,
    list_policies,
    process_escalation,
    promote_latest_alerts,
    reopen_alert,
    resolve_alert,
    update_policy,
)
from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from services.shared.utils.exceptions import (
    ResourceNotFoundError,
    ValidationError,
)
from services.shared.utils.pagination import PaginatedResponse, PaginationParams
from services.shared.utils.audit_client import emit_audit_event

router = APIRouter()
settings = get_settings()

get_current_user, require_roles, require_client_scope, effective_client_filter = (
    make_auth_dependencies(get_settings())
)

PLATFORM_ADMIN = "PLATFORM_ADMIN"
CLIENT_ADMIN = "CLIENT_ADMIN"
OPERATOR = "OPERATOR"

# Viewer/Auditor may only view alerts and policies, never act on them.
# Operator has full alerts access per spec ("Operator can have access to
# reports and alerts"). Delete stays admin-only everywhere, per
# "only client admin and system admin should be able to delete something".
action_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN, OPERATOR)
delete_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN)


async def _check_client_access(resource, current_user: CurrentUser):
    """Alerts/policies carry client_id directly but not in the URL, so
    per-item endpoints fetch the row first and check ownership here."""
    if current_user.is_unrestricted:
        return
    if str(resource.client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this client's alerts.",
        )


# ── Alert Endpoints ──────────────────────────────────────────────────

@router.get("/", response_model=PaginatedResponse[AlertResponse])
async def get_alerts(
        severity: Optional[str] = Query(None, description="Filter by severity: critical|warning|informational"),
        status: Optional[str] = Query(None, description="Filter by status: open|acknowledged|escalated|resolved|superseded"),
        client_id: Optional[uuid.UUID] = Query(None, description="Filter by client UUID"),
        asset_id: Optional[uuid.UUID] = Query(None, description="Filter by asset UUID"),
        date_from: Optional[str] = Query(None, description="ISO datetime lower bound"),
        date_to: Optional[str] = Query(None, description="ISO datetime upper bound"),
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=500),
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(get_current_user),
):
    """List alerts with pagination and filtering."""
    from datetime import datetime
    from app.schemas.alert import AlertStatus as AlertStatusEnum, Severity as SeverityEnum

    params = PaginationParams(page=page, page_size=page_size)

    severity_enum = None
    if severity:
        try:
            severity_enum = SeverityEnum(severity.lower())
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid severity: {severity}")

    status_enum = None
    if status:
        try:
            status_enum = AlertStatusEnum(status.lower())
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")

    dt_from = datetime.fromisoformat(date_from.replace("Z", "+00:00")) if date_from else None
    dt_to = datetime.fromisoformat(date_to.replace("Z", "+00:00")) if date_to else None

    scoped_client_id = effective_client_filter(
        current_user, str(client_id) if client_id else None
    )
    scoped_client_uuid = uuid.UUID(scoped_client_id) if scoped_client_id else None

    items, total = await list_alerts(
        session,
        severity=severity_enum,
        status=status_enum,
        client_id=scoped_client_uuid,
        asset_id=asset_id,
        date_from=dt_from,
        date_to=dt_to,
        offset=params.offset,
        limit=params.page_size,
    )

    return PaginatedResponse[AlertResponse].create(
        items=[AlertResponse.model_validate(i) for i in items],
        total=total,
        params=params,
    )


@router.post("/", response_model=AlertResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(make_internal_auth(get_settings()))])
async def post_alert(
        data: AlertCreate,
        session: AsyncSession = Depends(get_db),
):
    """Create a new alert.

    Service-to-service only: requires the X-Internal-Token header. Alerts
    are raised by the upload/analysis pipeline, not created from the UI.
    """
    try:
        alert = await create_alert(session, data)
    except ValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    # Refresh to load timeline relationship
    await session.refresh(alert, attribute_names=["timeline"])
    return AlertResponse.model_validate(alert)


@router.delete("/source-upload/{upload_id}", dependencies=[Depends(make_internal_auth(get_settings()))])
async def delete_alerts_for_source_upload(
        upload_id: uuid.UUID,
        session: AsyncSession = Depends(get_db),
):
    """Internal pipeline endpoint used by upload-service.

    Deletes alerts generated from one uploaded diagnostic file. Re-analysis
    does not use this. Alerts are deleted only when that file, or the asset,
    is deleted.
    """
    deleted = await delete_alerts_by_source_upload(session, upload_id)
    return {"deleted": deleted, "source_upload_id": str(upload_id)}


@router.delete("/source-asset/{asset_id}", dependencies=[Depends(make_internal_auth(get_settings()))])
async def delete_alerts_for_asset(
        asset_id: uuid.UUID,
        session: AsyncSession = Depends(get_db),
):
    """Internal cleanup endpoint used when an asset is permanently deleted."""
    deleted = await delete_alerts_by_asset(session, asset_id)
    return {"deleted": deleted, "asset_id": str(asset_id)}


@router.post("/apply-latest", dependencies=[Depends(make_internal_auth(get_settings()))])
async def apply_latest_alert_set(
        data: ApplyLatestAlerts,
        session: AsyncSession = Depends(get_db),
):
    """Internal pipeline endpoint. The latest generated file owns open alerts."""
    return await apply_latest_alerts(session, data)


class _CollectionStaleBody(BaseModel):
    asset_id: uuid.UUID
    client_id: uuid.UUID
    hostname: str = ""
    open: bool


@router.post("/collection-stale", dependencies=[Depends(make_internal_auth(get_settings()))])
async def collection_stale_alert(body: _CollectionStaleBody, session: AsyncSession = Depends(get_db)) -> dict:
    """Internal. Open or resolve the check-in alert for one asset."""
    return await set_collection_stale(
        session, asset_id=body.asset_id, client_id=body.client_id,
        hostname=body.hostname, open_alert=body.open,
    )


@router.post("/promote-latest", dependencies=[Depends(make_internal_auth(get_settings()))])
async def promote_latest_alert_set(
        data: PromoteLatestAlerts,
        session: AsyncSession = Depends(get_db),
):
    """Internal pipeline endpoint used after an uploaded file is deleted."""
    return await promote_latest_alerts(session, data.asset_id, data.keep_upload_id)


@router.get("/{alert_id}", response_model=AlertResponse)
async def get_alert_by_id(
        alert_id: uuid.UUID,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(get_current_user),
):
    """Retrieve a single alert including its full timeline."""
    try:
        alert = await get_alert(session, alert_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await _check_client_access(alert, current_user)
    return AlertResponse.model_validate(alert)


@router.put("/{alert_id}/acknowledge", response_model=AlertResponse)
async def put_acknowledge(
        alert_id: uuid.UUID,
        request: Request,
        req: AlertActionRequest,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(action_access),
):
    """Acknowledge an open alert."""
    try:
        alert = await get_alert(session, alert_id)
        await _check_client_access(alert, current_user)
        alert = await acknowledge_alert(
            session, alert_id, user_id=req.user_id, note=req.note
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except ValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AlertResponse.model_validate(alert)


@router.put("/{alert_id}/escalate", response_model=EscalationResult)
async def put_escalate(
        alert_id: uuid.UUID,
        request: Request,
        req: AlertActionRequest,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(action_access),
):
    """
    Escalate an alert.

    Checks matching escalation policies, waits the configured delay,
    dispatches multi-channel notifications, and transitions status.
    """
    try:
        alert = await get_alert(session, alert_id)
        await _check_client_access(alert, current_user)
        result = await process_escalation(
            session, alert_id, user_id=req.user_id
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except ValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await emit_audit_event(request=request, auth_service_url=settings.auth_service_url, action="update", resource_type="alert_escalation", resource_id=str(alert_id), tenant_id=str(alert.client_id), details={"client_id": str(alert.client_id), "alert_id": str(alert_id), "new_status": "escalated", "notifications_sent": result.notifications_sent})
    return result


@router.put("/{alert_id}/resolve", response_model=AlertResponse)
async def put_resolve(
        alert_id: uuid.UUID,
        request: Request,
        req: AlertActionRequest,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(action_access),
):
    """Resolve an alert (terminal state)."""
    try:
        alert = await get_alert(session, alert_id)
        await _check_client_access(alert, current_user)
        alert = await resolve_alert(
            session, alert_id, user_id=req.user_id, note=req.note
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except ValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AlertResponse.model_validate(alert)


@router.put("/{alert_id}/reopen", response_model=AlertResponse)
async def put_reopen(
        alert_id: uuid.UUID,
        request: Request,
        req: AlertActionRequest,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(action_access),
):
    """Reopen a previously resolved alert  -  the issue recurred, or it was resolved in error."""
    try:
        alert = await get_alert(session, alert_id)
        await _check_client_access(alert, current_user)
        alert = await reopen_alert(
            session, alert_id, user_id=req.user_id, note=req.note
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except ValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AlertResponse.model_validate(alert)


@router.put("/{alert_id}/restore-to-acknowledged", response_model=AlertResponse)
async def put_restore_to_acknowledged(
        alert_id: uuid.UUID,
        request: Request,
        req: AlertActionRequest,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(action_access),
):
    """Restore a resolved alert directly to Acknowledged, skipping a full reopen-then-acknowledge round trip."""
    from app.models.alert import AlertStatus
    try:
        alert = await get_alert(session, alert_id)
        await _check_client_access(alert, current_user)
        alert = await reopen_alert(
            session, alert_id, target_status=AlertStatus.ACKNOWLEDGED, user_id=req.user_id, note=req.note
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except ValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AlertResponse.model_validate(alert)


# ── Policy Endpoints ─────────────────────────────────────────────────

@router.get("/policies/", response_model=PaginatedResponse[AlertPolicyResponse])
async def get_policies(
        client_id: Optional[uuid.UUID] = Query(None, description="Filter by client UUID"),
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=500),
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(get_current_user),
):
    """List escalation policies with pagination."""
    params = PaginationParams(page=page, page_size=page_size)

    scoped_client_id = effective_client_filter(
        current_user, str(client_id) if client_id else None
    )
    scoped_client_uuid = uuid.UUID(scoped_client_id) if scoped_client_id else None

    items, total = await list_policies(
        session,
        client_id=scoped_client_uuid,
        offset=params.offset,
        limit=params.page_size,
    )
    return PaginatedResponse[AlertPolicyResponse].create(
        items=[AlertPolicyResponse.model_validate(i) for i in items],
        total=total,
        params=params,
    )


@router.post("/policies/", response_model=AlertPolicyResponse, status_code=status.HTTP_201_CREATED)
async def post_policy(
        data: AlertPolicyCreate,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(action_access),
):
    """Create a new escalation policy."""
    if not current_user.is_unrestricted and str(data.client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only create policies under your assigned client.",
        )
    try:
        policy = await create_policy(session, data)
    except ValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AlertPolicyResponse.model_validate(policy)


@router.put("/policies/{policy_id}", response_model=AlertPolicyResponse)
async def put_policy(
        policy_id: uuid.UUID,
        data: AlertPolicyUpdate,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(action_access),
):
    """Partially update an escalation policy.

    This also covers "toggle" actions from the UI (enable/disable a
    policy) since there's no separate toggle endpoint  -  both go through
    this same update path, so both are gated identically.
    """
    try:
        existing = await get_policy(session, policy_id)
        await _check_client_access(existing, current_user)
        policy = await update_policy(session, policy_id, data)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except ValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AlertPolicyResponse.model_validate(policy)


@router.delete("/policies/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy_by_id(
        policy_id: uuid.UUID,
        session: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(delete_access),
):
    """Delete an escalation policy. Admin-only."""
    try:
        existing = await get_policy(session, policy_id)
        await _check_client_access(existing, current_user)
        await delete_policy(session, policy_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return None