"""Router for user profile, organisation, and notification settings."""

from __future__ import annotations

from typing import Annotated, Any

import redis.asyncio as redis_lib
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings as app_settings
from app.schemas.settings_schemas import (
    NotificationSettings,
    OrganizationResponse,
    OrganizationUpdate,
    ProfileResponse,
    ProfileUpdate,
)
from app.services.settings_service import (
    fetch_user_profile,
    get_notification_settings,
    get_organization_settings,
    update_notification_settings,
    update_organization_settings,
    update_user_profile,
)
from services.shared.utils.audit_client import emit_audit_event

import logging
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings", tags=["settings"])
security = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Redis client factory
# ---------------------------------------------------------------------------

async def get_redis():
    """Yield an async Redis connection."""
    client = redis_lib.from_url(app_settings.redis_url, decode_responses=True)
    try:
        yield client
    finally:
        await client.close()


# ---------------------------------------------------------------------------
# User ID extraction from JWT
# ---------------------------------------------------------------------------

from services.shared.auth_deps import make_auth_dependencies as _make_auth

_settings_current_user = _make_auth(app_settings)[0]


async def get_current_user_id(current_user=Depends(_settings_current_user)) -> str:
    """User id from a fully validated access token (signature, expiry,
    type and revocation are all checked by the shared dependency)."""
    return current_user.id


async def get_current_tenant(current_user=Depends(_settings_current_user)) -> str:
    """Organisation settings are scoped by the token's tenant, never by a
    client-supplied header."""
    if current_user.is_unrestricted:
        return "default"
    if not current_user.client_id:
        raise HTTPException(status_code=403, detail="No client has been assigned to this account.")
    return current_user.client_id


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

@router.get("/profile", response_model=ProfileResponse)
async def get_profile(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
        user_id: str = Depends(get_current_user_id),
):
    token = credentials.credentials if credentials else ""
    raw = await fetch_user_profile(user_id, token)
    return ProfileResponse(**raw)


@router.put("/profile", response_model=ProfileResponse)
async def update_profile(
        request: Request,
        data: ProfileUpdate,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
        user_id: str = Depends(get_current_user_id),
):
    token = credentials.credentials if credentials else ""
    raw = await update_user_profile(user_id, data, token)
    return ProfileResponse(**raw)


# ---------------------------------------------------------------------------
# Organisation settings
# ---------------------------------------------------------------------------

@router.get(
    "/organization",
    response_model=OrganizationResponse,
    summary="Get organisation settings",
    description="Retrieve organisation-level settings.",
)
async def get_organization(
        request: Request,
        tenant_id: str = Depends(get_current_tenant),
):
    from app.database import async_session_factory

    async with async_session_factory() as session:
        data = await get_organization_settings(session, tenant_id)
        return OrganizationResponse(**data)


@router.put(
    "/organization",
    response_model=OrganizationResponse,
    summary="Update organisation settings",
    description="Update organisation-level settings.",
)
async def update_organization(
        request: Request,
        data: OrganizationUpdate,
        tenant_id: str = Depends(get_current_tenant),
        current_user=Depends(_make_auth(app_settings)[1]("PLATFORM_ADMIN", "CLIENT_ADMIN")),
):
    from app.database import async_session_factory

    async with async_session_factory() as session:
        result = await update_organization_settings(session, tenant_id, data)
        return OrganizationResponse(**result)


# ---------------------------------------------------------------------------
# Integrations (read-only status; credentials live in the server .env)
# ---------------------------------------------------------------------------

def _env(*names: str) -> bool:
    import os

    return all((os.environ.get(n) or "").strip() for n in names)


@router.get("/integrations", summary="Which external integrations are configured (no secrets)")
async def get_integrations(
        current_user=Depends(_make_auth(app_settings)[1]("PLATFORM_ADMIN")),
):
    import os

    from app.services import zoho_crm
    from app.services.crm_registry import providers

    zoho_mail = _env("ZOHO_MAIL_ACCOUNT_ID") and (
        _env("ZOHO_ACCESS_TOKEN") or _env("ZOHO_CLIENT_ID", "ZOHO_CLIENT_SECRET", "ZOHO_REFRESH_TOKEN"))
    items = [
        {"id": "zoho_crm", "name": "Zoho CRM", "purpose": "Optional CRM provider. Zoho is included and stays off until configured",
         "configured": zoho_crm.configured(), "env": ["ZOHO_CLIENT_ID", "ZOHO_CLIENT_SECRET", "ZOHO_REFRESH_TOKEN"]},
        {"id": "zoho_mail", "name": "Zoho Mail API", "purpose": "Sends alert e-mails",
         "configured": bool(zoho_mail), "env": ["ZOHO_MAIL_ACCOUNT_ID", "ZOHO_MAIL_FROM_ADDRESS"]},
        {"id": "smtp", "name": "SMTP (Zoho Mail)", "purpose": "Sends scheduled report e-mails",
         "configured": _env("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD"),
         "detail": os.environ.get("SMTP_HOST", ""), "env": ["SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD"]},
        {"id": "twilio_sms", "name": "Twilio SMS", "purpose": "Sends alert text messages",
         "configured": _env("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"),
         "env": ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"]},
        {"id": "twilio_whatsapp", "name": "WhatsApp (Twilio)", "purpose": "Sends alert WhatsApp messages",
         "configured": _env("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM"),
         "env": ["TWILIO_WHATSAPP_FROM"]},
        {"id": "microsoft_sso", "name": "Microsoft Entra ID", "purpose": "Single sign-on",
         "configured": _env("AUTH_MICROSOFT_TENANT_ID", "AUTH_MICROSOFT_CLIENT_ID", "AUTH_MICROSOFT_REDIRECT_URI"),
         "env": ["AUTH_MICROSOFT_TENANT_ID", "AUTH_MICROSOFT_CLIENT_ID", "AUTH_MICROSOFT_CLIENT_SECRET"]},
        {"id": "siem", "name": "SIEM export", "purpose": "Streams the audit trail to a security monitoring system",
         "configured": (os.environ.get("SIEM_ENABLED", "").lower() == "true"),
         "detail": os.environ.get("SIEM_TRANSPORTS", ""), "env": ["SIEM_ENABLED", "SIEM_TRANSPORTS"]},
    ]
    return {"items": items, "providers": providers(), "note": "Credentials are set in the server .env file and are never shown here."}


# ---------------------------------------------------------------------------
# Notification preferences
# ---------------------------------------------------------------------------

@router.get(
    "/notifications",
    response_model=NotificationSettings,
    summary="Get notification preferences",
    description="Retrieve the user's notification preferences (Redis-backed).",
)
async def get_notifications(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        redis: Any = Depends(get_redis),
):
    return await get_notification_settings(redis, user_id)


@router.put(
    "/notifications",
    response_model=NotificationSettings,
    summary="Update notification preferences",
    description="Persist updated notification preferences to Redis.",
)
async def update_notifications(
        request: Request,
        data: NotificationSettings,
        user_id: str = Depends(get_current_user_id),
        redis: Any = Depends(get_redis),
):
    return await update_notification_settings(redis, user_id, data)
# ---------------------------------------------------------------------------
# System-type threshold defaults + per-asset overrides
# ---------------------------------------------------------------------------

async def _trigger_asset_reevaluation(asset_id: str) -> dict:
    """Re-run stored analyses against current policy and surface failures.

    Asset threshold saves use this synchronously so the UI cannot report a
    successful threshold change while re-evaluation silently failed in a
    background task. System-wide defaults may still schedule it in the
    background because they can affect many assets.
    """
    import httpx
    async with httpx.AsyncClient(timeout=120.0) as client:
        from services.shared.internal_auth import internal_headers
        response = await client.post(
            f"{app_settings.upload_service_url}/api/v1/analysis/by-asset/{asset_id}/reevaluate-thresholds",
            headers=internal_headers(app_settings),
        )
        response.raise_for_status()
        payload = response.json()
    failed = [r for r in payload.get("results", []) if r.get("status") == "failed"]
    if failed:
        raise RuntimeError(f"Threshold re-evaluation failed for {len(failed)} analysis record(s): {failed[0].get('error', 'unknown error')}")
    return payload

from app.schemas.settings_schemas import ThresholdBundle, EffectiveThresholdBundle
from app.services.settings_service import (
    get_system_thresholds, save_system_thresholds,
    get_asset_thresholds, save_asset_thresholds, clear_asset_thresholds,
)
from services.shared.auth_deps import make_auth_dependencies
from app.services import asset_service as asset_svc

_threshold_current_user, _threshold_require_roles, _, _ = make_auth_dependencies(app_settings)
_threshold_write = _threshold_require_roles("PLATFORM_ADMIN", "CLIENT_ADMIN", "OPERATOR")


def _threshold_tenant(current_user) -> str:
    # Platform admins use a shared global defaults namespace. Restricted
    # users get tenant-specific defaults so one client's policy cannot leak
    # into another client's assets.
    return "global" if current_user.is_unrestricted else (current_user.client_id or "default")


@router.get("/thresholds/defaults", response_model=ThresholdBundle)
async def read_system_threshold_defaults(
        system_type: str,
        current_user=Depends(_threshold_current_user),
):
    from app.database import async_session_factory
    async with async_session_factory() as session:
        return ThresholdBundle(**await get_system_thresholds(session, _threshold_tenant(current_user), system_type))


@router.put("/thresholds/defaults", response_model=ThresholdBundle)
async def write_system_threshold_defaults(
        system_type: str,
        data: ThresholdBundle,
        background_tasks: BackgroundTasks,
        current_user=Depends(_threshold_write),
):
    from app.database import async_session_factory
    async with async_session_factory() as session:
        payload = data.model_dump()
        saved = ThresholdBundle(**await save_system_thresholds(session, _threshold_tenant(current_user), system_type, payload))
        # Defaults affect assets only when they do not have their own override.
        # Schedule matching-system analyses for re-evaluation without holding up
        # the Settings save response.
        try:
            from sqlalchemy import select, func
            from app.models.asset import Asset
            stmt = select(Asset.id).where(func.upper(func.coalesce(Asset.os_version, '')).like(f"%{system_type.upper()}%"))
            ids = (await session.execute(stmt)).scalars().all()
            for aid in ids:
                background_tasks.add_task(_trigger_asset_reevaluation, str(aid))
        except Exception as exc:
            logger.warning("Could not schedule default-threshold re-evaluation: %s", exc)
        return saved


@router.get("/thresholds/assets/{asset_id}", response_model=EffectiveThresholdBundle)
async def read_asset_thresholds(
        asset_id: str,
        system_type: str,
        current_user=Depends(_threshold_current_user),
):
    from app.database import async_session_factory
    async with async_session_factory() as session:
        asset = await asset_svc.get_asset_by_id(session, asset_id)
        if not current_user.is_unrestricted and str(asset.tenant_id) != current_user.client_id:
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="You do not have access to this asset.")
        tenant = "global" if current_user.is_unrestricted else (str(asset.tenant_id) if asset.tenant_id else "default")
        return EffectiveThresholdBundle(**await get_asset_thresholds(
            session, tenant, asset_id, system_type, getattr(asset, "os_version", None),
        ))


@router.put("/thresholds/assets/{asset_id}", response_model=EffectiveThresholdBundle)
async def write_asset_thresholds(
        request: Request,
        asset_id: str,
        system_type: str,
        data: ThresholdBundle,
        background_tasks: BackgroundTasks,
        current_user=Depends(_threshold_write),
):
    from app.database import async_session_factory
    async with async_session_factory() as session:
        asset = await asset_svc.get_asset_by_id(session, asset_id)
        if not current_user.is_unrestricted and str(asset.tenant_id) != current_user.client_id:
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="You do not have access to this asset.")
        tenant = "global" if current_user.is_unrestricted else (str(asset.tenant_id) if asset.tenant_id else "default")
        saved = EffectiveThresholdBundle(**await save_asset_thresholds(session, tenant, asset_id, system_type, data.model_dump()))
        try:
            await _trigger_asset_reevaluation(asset_id)
        except Exception as exc:
            logger.exception("Thresholds saved but re-evaluation failed for asset %s", asset_id)
            from fastapi import HTTPException
            raise HTTPException(status_code=502, detail=f"Thresholds were saved, but analysis re-evaluation failed: {exc}")
        await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update", resource_type="asset_thresholds", resource_id=asset_id, tenant_id=str(asset.tenant_id) if asset.tenant_id else None, details={"client_id": str(asset.tenant_id) if asset.tenant_id else None, "asset_id": asset_id, "system_type": system_type, "overall_warning_score": saved.overall_warning_score, "overall_critical_score": saved.overall_critical_score})
        return saved


@router.delete("/thresholds/assets/{asset_id}", status_code=204)
async def reset_asset_thresholds(
        request: Request,
        asset_id: str,
        background_tasks: BackgroundTasks,
        current_user=Depends(_threshold_write),
):
    from app.database import async_session_factory
    async with async_session_factory() as session:
        asset = await asset_svc.get_asset_by_id(session, asset_id)
        if not current_user.is_unrestricted and str(asset.tenant_id) != current_user.client_id:
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="You do not have access to this asset.")
        tenant = "global" if current_user.is_unrestricted else (str(asset.tenant_id) if asset.tenant_id else "default")
        await clear_asset_thresholds(session, tenant, asset_id)
        try:
            await _trigger_asset_reevaluation(asset_id)
        except Exception as exc:
            logger.exception("Threshold reset saved but re-evaluation failed for asset %s", asset_id)
            from fastapi import HTTPException
            raise HTTPException(status_code=502, detail=f"Threshold reset was saved, but analysis re-evaluation failed: {exc}")
        await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update", resource_type="asset_thresholds", resource_id=asset_id, tenant_id=str(asset.tenant_id) if asset.tenant_id else None, details={"client_id": str(asset.tenant_id) if asset.tenant_id else None, "asset_id": asset_id, "system_type": asset.system_type or asset.os_version or "AIX", "reset": True})


def _branding_client_id(current_user, client_id: str | None) -> str:
    """Client admins can only edit their own client. Platform admins pass client_id."""
    if current_user.is_unrestricted:
        if not client_id:
            raise HTTPException(status_code=400, detail="Choose a client to edit report branding.")
        return client_id
    own = current_user.client_id or ""
    if client_id and client_id != own:
        raise HTTPException(status_code=403, detail="You do not have access to this client.")
    if not own:
        raise HTTPException(status_code=400, detail="No client is assigned to this account.")
    return own


@router.get("/health-catalog", summary="Category catalogue used for scoring, charts and thresholds")
async def read_health_catalog(current_user=Depends(_threshold_current_user)):
    from services.shared.health_catalog import catalogue_payload
    return catalogue_payload()


@router.get("/branding", summary="Per-client report branding. Defaults match the current Baseline header.")
async def read_branding(
        client_id: str | None = None,
        current_user=Depends(_threshold_current_user),
):
    from app.database import async_session_factory
    from app.services.settings_service import get_client_branding

    target = _branding_client_id(current_user, client_id)
    async with async_session_factory() as session:
        return await get_client_branding(session, target)


@router.put("/branding", summary="Save a client's report logo and colours")
async def write_branding(
        request: Request,
        payload: dict,
        client_id: str | None = None,
        current_user=Depends(_threshold_write),
):
    from app.database import async_session_factory
    from app.services.settings_service import save_client_branding
    from services.shared.utils.exceptions import ValidationError

    if current_user.role not in ("PLATFORM_ADMIN", "CLIENT_ADMIN") and not current_user.is_unrestricted:
        raise HTTPException(status_code=403, detail="Only an administrator can change report branding.")
    target = _branding_client_id(current_user, client_id)
    try:
        async with async_session_factory() as session:
            saved = await save_client_branding(session, target, payload or {})
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    await emit_audit_event(
        request=request, auth_service_url=app_settings.auth_service_url, action="update",
        resource_type="client_branding", resource_id=target, tenant_id=target,
        details={"client_id": target, "using_default": saved["using_default"], "has_logo": bool(saved.get("logo_data_uri"))},
    )
    return saved
