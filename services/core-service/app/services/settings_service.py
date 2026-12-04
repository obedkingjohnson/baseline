"""Settings service - profile, organisation, notifications."""

from __future__ import annotations

import json
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException

from app.config import settings as app_settings
from app.schemas.settings_schemas import NotificationSettings, OrganizationUpdate, ProfileUpdate

AUTH_SERVICE_URL = app_settings.auth_service_url


# ---------------------------------------------------------------------------
# Profile (proxied to auth-service)
# ---------------------------------------------------------------------------
async def fetch_user_profile(user_id: str, token: str = "") -> dict:
    """Fetch user profile from auth-service."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{AUTH_SERVICE_URL}/api/v1/users/{user_id}",
            headers=headers,
            timeout=10,
        )
        if resp.status_code >= 400:
            raise HTTPException(status_code=resp.status_code, detail=resp.json().get("detail", "Failed to fetch profile") if resp.headers.get("content-type", "").startswith("application/json") else "Failed to fetch profile")
        data = resp.json()
        return {
            "id": str(data.get("id", user_id)),
            "email": data.get("email", ""),
            "full_name": data.get("full_name") or "",
            "phone": data.get("phone") or "",
            "job_title": data.get("job_title") or "",
            "role": data.get("role", ""),
            "mfa_enabled": data.get("mfa_enabled", False),
            "timezone": "Africa/Lagos",
            "language": "en",
            "created_at": data.get("created_at"),
        }


async def update_user_profile(user_id: str, data: ProfileUpdate, token: str = "") -> dict:
    """Update user profile via auth-service PATCH endpoint."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient() as client:
        resp = await client.patch(
            f"{AUTH_SERVICE_URL}/api/v1/users/{user_id}/profile",
            json=data.model_dump(exclude_none=True),
            headers=headers,
            timeout=10,
        )
        if resp.status_code >= 400:
            raise HTTPException(status_code=resp.status_code, detail="Failed to update profile")
    return await fetch_user_profile(user_id, token)


# ---------------------------------------------------------------------------
# Organisation settings (DB-backed via system_settings table)
# ---------------------------------------------------------------------------

def _org_key(tenant_id: str) -> str:
    # One record per tenant ("default" is the platform operator itself).
    return f"org:settings:{tenant_id}"


def _platform_defaults() -> dict:
    import os

    return {
        "name": os.environ.get("ORGANIZATION_NAME", "").strip(),
        "industry": "",
        "website": "",
        "country": "",
    }


_EMPTY_ADDRESS = {"street": "", "city": "", "state": "", "zip": "", "country": ""}
_CLIENT_FIELDS = ("name", "industry", "contact_name", "contact_email", "contact_phone", "address")


async def _client_row(session: AsyncSession, tenant_id: str):
    from app.models.client import Client

    try:
        return await session.get(Client, tenant_id)
    except Exception:
        return None


async def get_organization_settings(session: AsyncSession, tenant_id: str) -> dict:
    """Organisation details for this tenant. For a client tenant the
    identity fields (name, industry, contacts, address) come from the
    client record, so Clients and Settings always agree. Nothing is
    hard-coded: the platform record starts from ORGANIZATION_NAME."""
    data = {**_platform_defaults(), "description": "", "contact_name": "", "contact_email": "",
            "contact_phone": "", "support_email": "", "address": dict(_EMPTY_ADDRESS)}
    row = (await session.execute(text("SELECT value FROM system_settings WHERE key = :key"),
                                 {"key": _org_key(tenant_id)})).scalar_one_or_none()
    if row:
        data.update({k: v for k, v in json.loads(row).items() if k in data})
    if tenant_id != "default":
        client = await _client_row(session, tenant_id)
        if client is not None:
            for f in _CLIENT_FIELDS:
                value = getattr(client, f, None)
                if value is not None:
                    data[f] = value
    data["address"] = {**_EMPTY_ADDRESS, **(data.get("address") or {})}
    return data


async def update_organization_settings(
        session: AsyncSession, tenant_id: str, data: OrganizationUpdate
) -> dict:
    """Merge the submitted fields into the tenant's record (fields left out
    are unchanged). Client identity fields are written to the client row."""
    payload = data.model_dump(exclude_unset=True)
    if "name" in payload and not (payload["name"] or "").strip():
        raise HTTPException(status_code=422, detail="Organisation name cannot be empty.")
    if tenant_id != "default":
        client = await _client_row(session, tenant_id)
        if client is not None:
            for f in _CLIENT_FIELDS:
                if f in payload:
                    setattr(client, f, payload[f].strip() if isinstance(payload[f], str) else payload[f])
    row = (await session.execute(text("SELECT value FROM system_settings WHERE key = :key"),
                                 {"key": _org_key(tenant_id)})).scalar_one_or_none()
    stored = json.loads(row) if row else {}
    stored.update(payload)
    await session.execute(
        text("INSERT INTO system_settings (key, value) VALUES (:key, :value) "
             "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"),
        {"key": _org_key(tenant_id), "value": json.dumps(stored)},
    )
    await session.commit()
    return await get_organization_settings(session, tenant_id)


# ---------------------------------------------------------------------------
# Notification preferences (Redis-backed)
# ---------------------------------------------------------------------------

async def get_notification_settings(redis: Any, user_id: str) -> dict:
    """Load notification preferences from Redis, falling back to defaults."""
    key = f"notif:{user_id}"
    try:
        raw = await redis.get(key)
        if raw:
            return json.loads(raw)
    except Exception:
        pass
    return {
        "in_platform_enabled": True,
        "email_enabled": True,
        "webhook_enabled": False,
        "email_frequency": "immediate",
        "alert_notifications": True,
        "health_summaries": True,
        "report_availability": True,
        "maintenance_windows": False,
        "webhook_url": None,
    }


async def update_notification_settings(
        redis: Any, user_id: str, data: NotificationSettings
) -> dict:
    """Persist notification preferences to Redis with 30-day TTL."""
    key = f"notif:{user_id}"
    payload = data.model_dump()
    try:
        await redis.set(key, json.dumps(payload), ex=86400 * 30)
    except Exception:
        pass
    return payload

# ---------------------------------------------------------------------------
# System-type defaults + per-asset threshold overrides
# ---------------------------------------------------------------------------

def _threshold_key(scope: str, tenant_id: str, subject: str) -> str:
    safe_tenant = tenant_id or "default"
    safe_subject = subject.strip().upper()
    return f"thresholds:{scope}:{safe_tenant}:{safe_subject}"


async def _load_json_setting(session: AsyncSession, key: str) -> dict | None:
    try:
        result = await session.execute(
            text("SELECT value FROM system_settings WHERE key = :key"), {"key": key}
        )
        row = result.scalar_one_or_none()
        if not row:
            return None
        if isinstance(row, dict):
            return row
        return json.loads(row)
    except Exception:
        return None


async def _save_json_setting(session: AsyncSession, key: str, payload: dict) -> dict:
    await session.execute(
        text("""
             INSERT INTO system_settings (key, value)
             VALUES (:key, :value)
             ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
             """),
        {"key": key, "value": json.dumps(payload)},
    )
    await session.commit()
    return payload


async def get_system_thresholds(session: AsyncSession, tenant_id: str, system_type: str) -> dict:
    key = _threshold_key("system", tenant_id, system_type)
    return await _load_json_setting(session, key) or {
        "system_type": system_type, "overall_warning_score": 70, "overall_critical_score": 40, "categories": []
    }


async def save_system_thresholds(session: AsyncSession, tenant_id: str, system_type: str, payload: dict) -> dict:
    key = _threshold_key("system", tenant_id, system_type)
    payload = {**payload, "system_type": system_type}
    return await _save_json_setting(session, key, payload)


def _policy_categories(metrics: dict) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    for (ckey, mkey), metric in metrics.items():
        if metric.get("warning_threshold") is None or metric.get("critical_threshold") is None:
            continue
        grouped.setdefault(ckey, []).append({
            "metric_name": mkey,
            "label": metric.get("label"),
            "warning_threshold": metric.get("warning_threshold"),
            "critical_threshold": metric.get("critical_threshold"),
            "low_threshold": metric.get("low_threshold"),
            "unit": metric.get("unit"),
            "direction": metric.get("direction") or "above",
            "enabled": metric.get("enabled", True),
            "origin": metric.get("origin"),
        })
    return [{"category": category, "metrics": rows} for category, rows in grouped.items()]


async def get_asset_thresholds(session: AsyncSession, tenant_id: str, asset_id: str, system_type: str, os_version: str | None = None) -> dict:
    """Same precedence as the evaluator: asset override, tenant default, global default, type aliases."""
    from services.shared.threshold_policy import resolve_policy

    resolved = await resolve_policy(
        session, asset_id=asset_id, tenant_id=tenant_id, system_type=system_type, os_version=os_version,
    )
    system_bundle = resolved.get("system_bundle") or {}
    override_bundle = resolved.get("override_bundle") or {}
    return {
        "asset_id": asset_id,
        "system_type": system_type,
        "source": resolved["source"],
        "overall_warning_score": resolved["overall_warning_score"],
        "overall_critical_score": resolved["overall_critical_score"],
        "overall_low_score": resolved.get("overall_low_score", 85),
        "categories": _policy_categories(resolved["metrics"]),
        "default_categories": system_bundle.get("categories", []),
        "override_categories": override_bundle.get("categories", []),
    }


async def save_asset_thresholds(session: AsyncSession, tenant_id: str, asset_id: str, system_type: str, payload: dict) -> dict:
    key = _threshold_key("asset", tenant_id, asset_id)
    await _save_json_setting(session, key, {**payload, "system_type": system_type})
    return await get_asset_thresholds(session, tenant_id, asset_id, system_type)


async def get_client_branding(session: AsyncSession, client_id: str) -> dict:
    from services.shared.branding import branding_key, normalise_branding

    stored = await _load_json_setting(session, branding_key(client_id))
    return normalise_branding(stored, client_id)


async def save_client_branding(session: AsyncSession, client_id: str, payload: dict) -> dict:
    from services.shared.branding import branding_key, normalise_branding, validate_logo

    current = await _load_json_setting(session, branding_key(client_id)) or {}
    logo = current.get("logo_data_uri")
    if "logo_data_uri" in payload:
        logo = validate_logo(payload.get("logo_data_uri"))
    stored = {
        "logo_data_uri": logo,
        "primary_color": payload.get("primary_color", current.get("primary_color")),
        "accent_color": payload.get("accent_color", current.get("accent_color")),
    }
    await _save_json_setting(session, branding_key(client_id), stored)
    return normalise_branding(stored, client_id)


async def clear_asset_thresholds(session: AsyncSession, tenant_id: str, asset_id: str) -> None:
    key = _threshold_key("asset", tenant_id, asset_id)
    await session.execute(text("DELETE FROM system_settings WHERE key = :key"), {"key": key})
    await session.commit()
