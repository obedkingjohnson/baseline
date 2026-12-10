"""Router for Client, BusinessUnit, and SystemGroup endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.database import get_db
from app.schemas.client import (
    BusinessUnitCreate,
    BusinessUnitResponse,
    BusinessUnitUpdate,
    ClientCreate,
    ClientHierarchyResponse,
    ClientListResponse,
    ClientResponse,
    ClientUpdate,
    SystemGroupCreate,
    SystemGroupResponse,
    SystemGroupUpdate,
)
from app.services import client_service as svc
from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from services.shared.utils.pagination import PaginationParams
from services.shared.utils.audit_client import emit_audit_event

router = APIRouter(prefix="/clients", tags=["clients"])

get_current_user, require_roles, require_client_scope, effective_client_filter = (
    make_auth_dependencies(app_settings)
)

PLATFORM_ADMIN = "PLATFORM_ADMIN"
CLIENT_ADMIN = "CLIENT_ADMIN"

# Only platform/client admins may create, edit, or delete clients and
# everything nested under them (business units, system groups). Every
# other role  -  including Operator and Viewer, who may only *view*  -  hits
# this same gate for any write action.
write_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN)
create_client_access = require_roles(PLATFORM_ADMIN)
# Deactivating a client signs out everyone in it and, after the retention
# period, deletes all of its data, so like creating one it is Platform Admin
# only. A Client Admin cannot deactivate (or restore) their own client.
retention_access = require_roles(PLATFORM_ADMIN)


def _ensure_client_write_scope(client_id: str, current_user: CurrentUser) -> None:
    if current_user.is_unrestricted:
        return
    if not current_user.client_id or str(client_id) != str(current_user.client_id):
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="You can only manage your assigned client.")


# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------
@router.get(
    "/",
    response_model=ClientListResponse,
    summary="List clients",
    description="Return a paginated list of clients, optionally tenant-scoped.",
)
async def list_clients(
        request: Request,
        db: AsyncSession = Depends(get_db),
        pagination: PaginationParams = Depends(),
        include_inactive: bool = Query(False, description="Include deactivated clients (same as status=all)"),
        status_filter: Optional[str] = Query(
            None, alias="status", pattern="^(active|deactivated|all)$",
            description="active (default), deactivated (in the retention period) or all"),
        tenant_id: Optional[str] = Query(None, description="Filter by tenant"),
        current_user: CurrentUser = Depends(get_current_user),
):
    # Restricted users (Operator/Viewer/Auditor with a client assigned)
    # can never see other clients, regardless of what they pass here.
    scoped_tenant_id = effective_client_filter(current_user, tenant_id)

    result = await svc.list_clients(
        session=db,
        pagination=pagination,
        tenant_id=scoped_tenant_id,
        include_inactive=include_inactive,
        status=status_filter,
    )
    return ClientListResponse(
        items=[ClientResponse.model_validate(c) for c in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        pages=result.pages,
    )


@router.post(
    "/",
    response_model=ClientResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create client",
)
async def create_client(
        request: Request,
        data: ClientCreate,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(create_client_access),
):
    client = await svc.create_client(db, data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create", resource_type="client", resource_id=str(client.id), tenant_id=str(client.id), details={"client_id": str(client.id), "client_name": client.name})
    return ClientResponse.model_validate(client)


@router.get(
    "/{client_id}",
    response_model=ClientHierarchyResponse,
    summary="Get client with hierarchy",
)
async def get_client(
        client_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(require_client_scope("client_id")),
):
    return await svc.get_client_with_hierarchy(db, client_id)


@router.put(
    "/{client_id}",
    response_model=ClientResponse,
    summary="Update client",
)
async def update_client(
        client_id: str,
        request: Request,
        data: ClientUpdate,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    _ensure_client_write_scope(client_id, current_user)
    await svc.ensure_client_writable(db, client_id)
    if data.is_active is False:
        raise HTTPException(status_code=422, detail="Use Deactivate client to deactivate a client.")
    client = await svc.update_client(db, client_id, data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update", resource_type="client", resource_id=client_id, tenant_id=client_id, details={"client_id": client_id, "client_name": client.name, "changes": data.model_dump(exclude_unset=True)})
    return ClientResponse.model_validate(client)


async def _deactivate(client_id: str, request: Request, db: AsyncSession,
                      current_user: CurrentUser) -> ClientResponse:
    from services.shared import client_retention
    from services.shared.token_denylist import _client as redis_client, revoke_user_sessions

    client, effects = await svc.deactivate_client(db, client_id, current_user.id)
    # Block sign-in and API access before the change is committed: if Redis
    # is down the request fails and nothing changes.
    try:
        r = redis_client(app_settings.session_redis_url)
        await client_retention.mark_deactivated(r, str(client_id))
        for user_id in effects["user_ids"]:
            await revoke_user_sessions(r, user_id)
    except Exception:
        await db.rollback()
        raise HTTPException(status_code=503, detail="Could not end the client's sessions. Nothing was changed.")
    await db.commit()
    await db.refresh(client)
    await emit_audit_event(
        request=request, auth_service_url=app_settings.auth_service_url, action="delete",
        resource_type="client", resource_id=client_id, tenant_id=client_id,
        details={"event": "client_deactivated", "client_id": client_id, "client_name": client.name,
                 "purge_after": client.purge_after.isoformat(),
                 "retention_days": client_retention.RETENTION_DAYS,
                 "enrolment_tokens_revoked": effects["enrolment_tokens_revoked"],
                 "agents_revoked": effects["agents_revoked"],
                 "users_signed_out": len(effects["user_ids"])})
    return ClientResponse.model_validate(client)


@router.delete(
    "/{client_id}",
    response_model=ClientResponse,
    summary="Deactivate client (starts the retention period)",
    description="Same as POST /clients/{client_id}/deactivate. Kept for existing callers.",
)
async def delete_client(
        client_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(retention_access),
):
    return await _deactivate(client_id, request, db, current_user)


@router.post(
    "/{client_id}/deactivate",
    response_model=ClientResponse,
    summary="Deactivate client (starts the retention period)",
    description=("Signs out the client's users and blocks their access, revokes collection tokens, "
                 "pauses alerts, scheduled reports and uploads, and schedules every row and file of "
                 "the client for permanent deletion after the retention period. Platform Admin only."),
)
async def deactivate_client(
        client_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(retention_access),
):
    return await _deactivate(client_id, request, db, current_user)


@router.post(
    "/{client_id}/restore",
    response_model=ClientResponse,
    summary="Restore a deactivated client before its data is deleted",
)
async def restore_client(
        client_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(retention_access),
):
    from services.shared import client_retention
    from services.shared.token_denylist import _client as redis_client

    client = await svc.restore_client(db, client_id)
    try:
        await client_retention.clear_deactivated(redis_client(app_settings.session_redis_url), str(client_id))
    except Exception:
        await db.rollback()
        raise HTTPException(status_code=503, detail="Could not lift the sign-in block. Nothing was changed.")
    await db.commit()
    await db.refresh(client)
    await emit_audit_event(
        request=request, auth_service_url=app_settings.auth_service_url, action="update",
        resource_type="client", resource_id=client_id, tenant_id=client_id,
        details={"event": "client_restored", "client_id": client_id, "client_name": client.name,
                 "note": "Collection tokens stay revoked. Create new ones under Collection."})
    return ClientResponse.model_validate(client)


# ---------------------------------------------------------------------------
# Business Units
# ---------------------------------------------------------------------------
@router.get(
    "/{client_id}/business-units",
    response_model=list[BusinessUnitResponse],
    summary="List business units",
)
async def list_business_units(
        client_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        pagination: PaginationParams = Depends(),
        current_user: CurrentUser = Depends(require_client_scope("client_id")),
):
    result = await svc.list_business_units(db, client_id, pagination)
    return [BusinessUnitResponse.model_validate(bu) for bu in result.items]


@router.post(
    "/{client_id}/business-units",
    response_model=BusinessUnitResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create business unit",
)
async def create_business_unit(
        client_id: str,
        request: Request,
        data: BusinessUnitCreate,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    _ensure_client_write_scope(client_id, current_user)
    await svc.ensure_client_writable(db, client_id)
    bu = await svc.create_business_unit(db, client_id, data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create", resource_type="business_unit", resource_id=str(bu.id), tenant_id=client_id, details={"client_id": client_id, "name": bu.name, "changes": data.model_dump(exclude_unset=True)})
    return BusinessUnitResponse.model_validate(bu)


@router.put(
    "/{client_id}/business-units/{bu_id}",
    response_model=BusinessUnitResponse,
    summary="Update business unit",
)
async def update_business_unit(
        client_id: str,
        bu_id: str,
        request: Request,
        data: BusinessUnitUpdate,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    _ensure_client_write_scope(client_id, current_user)
    await svc.ensure_client_writable(db, client_id)
    bu = await svc.update_business_unit(db, bu_id, data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update", resource_type="business_unit", resource_id=bu_id, tenant_id=client_id, details={"client_id": client_id, "name": bu.name, "changes": data.model_dump(exclude_unset=True)})
    return BusinessUnitResponse.model_validate(bu)


@router.delete(
    "/{client_id}/business-units/{bu_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete business unit",
)
async def delete_business_unit(
        client_id: str,
        bu_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    _ensure_client_write_scope(client_id, current_user)
    await svc.ensure_client_writable(db, client_id)
    await svc.delete_business_unit(db, bu_id)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="delete", resource_type="business_unit", resource_id=bu_id, tenant_id=client_id, details={"client_id": client_id})


# ---------------------------------------------------------------------------
# System Groups
# ---------------------------------------------------------------------------
@router.get(
    "/{client_id}/system-groups",
    response_model=list[SystemGroupResponse],
    summary="List system groups",
)
async def list_system_groups(
        client_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        pagination: PaginationParams = Depends(),
        current_user: CurrentUser = Depends(require_client_scope("client_id")),
):
    result = await svc.list_system_groups(db, client_id, pagination)
    return [SystemGroupResponse.model_validate(sg) for sg in result.items]


@router.post(
    "/{client_id}/system-groups",
    response_model=SystemGroupResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create system group",
)
async def create_system_group(
        client_id: str,
        request: Request,
        data: SystemGroupCreate,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    _ensure_client_write_scope(client_id, current_user)
    await svc.ensure_client_writable(db, client_id)
    sg = await svc.create_system_group(db, client_id, data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create", resource_type="system_group", resource_id=str(sg.id), tenant_id=client_id, details={"client_id": client_id, "name": sg.name, "changes": data.model_dump(exclude_unset=True)})
    return SystemGroupResponse.model_validate(sg)


@router.put(
    "/{client_id}/system-groups/{sg_id}",
    response_model=SystemGroupResponse,
    summary="Update system group",
)
async def update_system_group(
        client_id: str,
        sg_id: str,
        request: Request,
        data: SystemGroupUpdate,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    _ensure_client_write_scope(client_id, current_user)
    await svc.ensure_client_writable(db, client_id)
    sg = await svc.update_system_group(db, sg_id, data)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update", resource_type="system_group", resource_id=sg_id, tenant_id=client_id, details={"client_id": client_id, "name": sg.name, "changes": data.model_dump(exclude_unset=True)})
    return SystemGroupResponse.model_validate(sg)


@router.delete(
    "/{client_id}/system-groups/{sg_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete system group",
)
async def delete_system_group(
        client_id: str,
        sg_id: str,
        request: Request,
        db: AsyncSession = Depends(get_db),
        current_user: CurrentUser = Depends(write_access),
):
    _ensure_client_write_scope(client_id, current_user)
    await svc.ensure_client_writable(db, client_id)
    await svc.delete_system_group(db, sg_id)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="delete", resource_type="system_group", resource_id=sg_id, tenant_id=client_id, details={"client_id": client_id})

# ---------------------------------------------------------------------------
# Zoho CRM sync (BRD 6.5.1)
# ---------------------------------------------------------------------------
@router.get("/crm-sync/status", summary="Zoho CRM sync configuration and the latest run")
async def crm_sync_status(db: AsyncSession = Depends(get_db),
                          current_user: CurrentUser = Depends(create_client_access)):
    from sqlalchemy import func, select

    from app.models.client import Client
    from app.services import zoho_crm

    linked = (await db.execute(select(func.count()).select_from(Client)
                               .where(Client.zoho_account_id.is_not(None)))).scalar_one()
    return {"configured": zoho_crm.configured(),
            "interval_minutes": app_settings.zoho_crm_sync_interval_minutes,
            "module": app_settings.zoho_crm_module,
            "linked_clients": linked,
            "last_run": await zoho_crm.last_run(db)}


@router.post("/crm-sync", summary="Pull WhatsApp numbers from Zoho CRM now")
async def crm_sync(request: Request, db: AsyncSession = Depends(get_db),
                   current_user: CurrentUser = Depends(create_client_access)):
    from fastapi import HTTPException

    from app.services import zoho_crm

    import httpx

    try:
        stats = await zoho_crm.sync(db)
    except zoho_crm.ZohoNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except (RuntimeError, ValueError, httpx.HTTPError) as exc:
        await zoho_crm.record_run(db, False, error=str(exc)[:300])
        raise HTTPException(status_code=502, detail=f"Zoho CRM sync failed: {exc}")
    await zoho_crm.record_run(db, True, stats)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="crm_sync",
                           resource_type="client", details={k: v for k, v in stats.items() if k != "unmatched"})
    return stats
