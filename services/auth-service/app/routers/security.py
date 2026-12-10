"""Security settings: platform policy, login history and personal API keys.

* ``/auth/security-policy``  password rules, session timeout, API key rules
  (read: any signed-in user, so the UI can show the rules; write: platform
  admin).
* ``/auth/password-policy``  public, so the set-password screen can show
  the rules before the user has a session.
* ``/auth/retention-policy`` how long audit entries, health metrics and
  generated reports are kept (read: admins and auditors; write: platform
  admin). Applied by auth-service, analytics-service and report-service.
* ``/auth/login-history``    the caller's own sign-ins and failures.
* ``/auth/api-keys``         create, list and revoke the caller's keys.
* ``/auth/api-keys/token``   public: swap an API key for a short-lived
  access token (``X-API-Key`` header), so every service accepts it.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user, require_platform_admin
from app.models.api_key import ApiKey
from app.models.audit import AuditAction, AuditLog
from app.models.user import RoleEnum, User
from app.services import policy
from app.services.audit_service import write_audit_event
from services.shared import platform_settings as ps
from services.shared import rls
from services.shared.utils.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ValidationError,
)

router = APIRouter(prefix="/auth", tags=["Security settings"])
DB = Annotated[AsyncSession, Depends(get_db)]
KEY_PREFIX = "baseline_"


class SecurityPolicy(BaseModel):
    password: policy.PasswordPolicy
    session: policy.SessionPolicy
    api_keys: policy.ApiKeyPolicy


async def _security_policy(db: AsyncSession, fresh: bool = False) -> dict:
    return {
        "password": await policy.load(db, policy.PASSWORD_KEY, fresh),
        "session": await policy.load(db, policy.SESSION_KEY, fresh),
        "api_keys": await policy.load(db, policy.API_KEY_POLICY_KEY, fresh),
    }


@router.get("/password-policy", summary="Password rules (public)")
async def get_password_policy(db: DB) -> dict:
    rls.set_system_request()
    return await policy.load(db, policy.PASSWORD_KEY)


@router.get("/security-policy", summary="Password, session and API key policy")
async def get_security_policy(user: Annotated[User, Depends(get_current_user)], db: DB) -> dict:
    return await _security_policy(db, fresh=True)


@router.put("/security-policy", summary="Update the platform security policy (platform admin)")
async def put_security_policy(body: SecurityPolicy, request: Request,
                              actor: Annotated[User, Depends(require_platform_admin)], db: DB) -> dict:
    uid = str(actor.id)
    await policy.save(db, policy.PASSWORD_KEY, body.password, uid)
    await policy.save(db, policy.SESSION_KEY, body.session, uid)
    await policy.save(db, policy.API_KEY_POLICY_KEY, body.api_keys, uid)
    result = await _security_policy(db, fresh=True)
    await write_audit_event(db, action=AuditAction.UPDATE, actor=actor, request=request,
                            resource_type="security_policy", details=result)
    return result


_RETENTION_READERS = (RoleEnum.PLATFORM_ADMIN, RoleEnum.CLIENT_ADMIN, RoleEnum.AUDITOR)


@router.get("/retention-policy", summary="Data retention periods")
async def get_retention_policy(user: Annotated[User, Depends(get_current_user)], db: DB) -> dict:
    if user.role not in _RETENTION_READERS:
        raise AuthorizationError("Only administrators and auditors can view the retention policy.")
    data = await policy.load(db, ps.RETENTION_KEY, fresh=True)
    import os

    # Raw upload files are expired by the MinIO bucket lifecycle, set at deploy time.
    data["uploads_days"] = int(os.environ.get("UPLOAD_RETENTION_DAYS") or 395)
    return data


@router.put("/retention-policy", summary="Update data retention periods (platform admin)")
async def put_retention_policy(body: policy.RetentionPolicy, request: Request,
                               actor: Annotated[User, Depends(require_platform_admin)], db: DB) -> dict:
    if 0 < body.audit_days < 365:
        raise ValidationError("Audit entries must be kept for at least 365 days (0 keeps them forever).")
    data = await policy.save(db, ps.RETENTION_KEY, body, str(actor.id))
    await write_audit_event(db, action=AuditAction.UPDATE, actor=actor, request=request,
                            resource_type="retention_policy", details=data)
    return data


# ---------------------------------------------------------------------------
# Login history
# ---------------------------------------------------------------------------

@router.get("/login-history", summary="My recent sign-ins, sign-outs and failures")
async def login_history(user: Annotated[User, Depends(get_current_user)], db: DB,
                        limit: Annotated[int, Query(ge=1, le=200)] = 25) -> dict:
    actions = (AuditAction.LOGIN, AuditAction.LOGOUT, AuditAction.MFA_VERIFY)
    # The caller's own rows only. Failed sign-ins for an unknown account have
    # no tenant, so this read runs as a trusted lookup filtered by user id.
    uid = user.id
    await db.commit()
    rls.set_system_request()
    rows = (await db.execute(
        select(AuditLog).where(AuditLog.user_id == uid, AuditLog.action.in_(actions))
        .order_by(AuditLog.created_at.desc()).limit(limit))).scalars().all()
    return {"items": [{
        "time": r.created_at.isoformat() if r.created_at else None,
        "event": getattr(r.action, "value", r.action),
        "status": (r.details or {}).get("status", "success") if isinstance(r.details, dict) else "success",
        "reason": (r.details or {}).get("reason") if isinstance(r.details, dict) else None,
        "ip_address": r.ip_address,
        "user_agent": r.user_agent,
    } for r in rows]}


# ---------------------------------------------------------------------------
# API keys
# ---------------------------------------------------------------------------

class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    expires_in_days: Optional[int] = Field(90, ge=1, le=3650)


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _out(k: ApiKey) -> dict:
    now = datetime.now(timezone.utc)
    state = "revoked" if k.revoked_at else ("expired" if k.expires_at and k.expires_at < now else "active")
    return {"id": str(k.id), "name": k.name, "prefix": k.prefix, "status": state,
            "created_at": k.created_at.isoformat() if k.created_at else None,
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
            "expires_at": k.expires_at.isoformat() if k.expires_at else None,
            "revoked_at": k.revoked_at.isoformat() if k.revoked_at else None}


@router.get("/api-keys", summary="My API keys")
async def list_api_keys(user: Annotated[User, Depends(get_current_user)], db: DB) -> list:
    rows = (await db.execute(select(ApiKey).where(ApiKey.user_id == user.id)
                             .order_by(ApiKey.created_at.desc()))).scalars().all()
    return [_out(k) for k in rows]


@router.post("/api-keys", status_code=status.HTTP_201_CREATED,
             summary="Create an API key. The full key is returned once and never again.")
async def create_api_key(body: ApiKeyCreate, request: Request,
                         user: Annotated[User, Depends(get_current_user)], db: DB) -> dict:
    rules = await policy.load(db, policy.API_KEY_POLICY_KEY, fresh=True)
    if not rules["enabled"]:
        raise AuthorizationError("API keys are turned off by the platform administrator.")
    active = (await db.execute(select(func.count()).select_from(ApiKey).where(
        ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None)))).scalar_one()
    if active >= int(rules["max_per_user"]):
        raise ValidationError(f"You already have {active} keys. Revoke one first.")
    days = body.expires_in_days
    max_days = int(rules["max_lifetime_days"])
    if max_days and (days is None or days > max_days):
        raise ValidationError(f"Keys may last at most {max_days} days.")
    raw = KEY_PREFIX + secrets.token_urlsafe(32)
    key = ApiKey(user_id=user.id, client_id=user.client_id, name=body.name.strip(),
                 prefix=raw[:12], key_hash=_hash(raw),
                 expires_at=(datetime.now(timezone.utc) + timedelta(days=days)) if days else None)
    db.add(key)
    await db.commit()
    await db.refresh(key)
    await write_audit_event(db, action=AuditAction.CREATE, actor=user, request=request,
                            resource_type="api_key", resource_id=str(key.id), details={"name": key.name})
    return {**_out(key), "key": raw}


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Revoke one of my API keys")
async def revoke_api_key(key_id: UUID, request: Request,
                         user: Annotated[User, Depends(get_current_user)], db: DB) -> None:
    key = await db.get(ApiKey, key_id)
    if key is None or (key.user_id != user.id and user.role != RoleEnum.PLATFORM_ADMIN):
        raise NotFoundError("API key not found.")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(timezone.utc)
        await db.commit()
    await write_audit_event(db, action=AuditAction.DELETE, actor=user, request=request,
                            resource_type="api_key", resource_id=str(key_id))


@router.post("/api-keys/token", summary="Exchange an API key for a short-lived access token")
async def api_key_token(request: Request, db: DB,
                        x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None) -> dict:
    rls.set_system_request()  # unauthenticated: trusted lookup by key hash
    if not x_api_key or not x_api_key.startswith(KEY_PREFIX):
        raise AuthenticationError("A valid X-API-Key header is required.")
    rules = await policy.load(db, policy.API_KEY_POLICY_KEY)
    key = (await db.execute(select(ApiKey).where(ApiKey.key_hash == _hash(x_api_key)))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if (not rules["enabled"] or key is None or key.revoked_at is not None
            or (key.expires_at and key.expires_at < now)):
        raise AuthenticationError("Invalid, expired or revoked API key.")
    user = await db.get(User, key.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Invalid, expired or revoked API key.")
    from app.services.auth_service import ensure_client_active

    await ensure_client_active(db, user)
    key.last_used_at = now
    await db.commit()
    from app.services.auth_service import create_tokens

    tokens = create_tokens(user, settings.secret_key)
    lifetime = int(policy.access_token_lifetime().total_seconds())
    await write_audit_event(db, action=AuditAction.LOGIN, actor=user, request=request,
                            resource_type="session", details={"status": "success", "stage": "api_key",
                                                              "api_key": key.prefix})
    return {"access_token": tokens["access_token"], "token_type": "bearer", "expires_in": lifetime}
