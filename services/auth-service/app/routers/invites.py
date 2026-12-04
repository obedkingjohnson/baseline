"""Invite a member by email. The invitee sets a password from the link."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.user import RoleEnum, User
from services.shared import rls
from services.shared.security import hash_password
from services.shared.utils.exceptions import AuthorizationError, ConflictError, NotFoundError, ValidationError

router = APIRouter(tags=["Invites"])
ROLES = {role.value for role in RoleEnum}
CLIENT_ROLES = ROLES - {"PLATFORM_ADMIN"}


class InviteCreate(BaseModel):
    email: EmailStr
    role: str
    client_id: str | None = None
    full_name: str | None = Field(None, max_length=255)


class InviteAccept(BaseModel):
    token: str = Field(min_length=20)
    password: str = Field(min_length=12, max_length=200)
    full_name: str | None = Field(None, max_length=255)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _scope(actor: User, body: InviteCreate) -> str | None:
    if actor.role == RoleEnum.PLATFORM_ADMIN:
        if body.role not in ROLES:
            raise ValidationError("Choose one of the five roles.")
        return body.client_id
    if actor.role != RoleEnum.CLIENT_ADMIN:
        raise AuthorizationError("Only an administrator can invite members.")
    if body.role not in CLIENT_ROLES:
        raise ValidationError("Choose a role for this client.")
    if not actor.client_id:
        raise AuthorizationError("This account is not assigned to a client.")
    return str(actor.client_id)


@router.get("/users/invites")
async def list_invites(actor: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if actor.role not in (RoleEnum.PLATFORM_ADMIN, RoleEnum.CLIENT_ADMIN):
        raise AuthorizationError("Only an administrator can view invites.")
    from sqlalchemy import text
    rows = (await db.execute(text(
        "SELECT id::text, email, role, client_id::text, expires_at, accepted_at, created_at "
        "FROM member_invites ORDER BY created_at DESC"
    ))).mappings().all()
    return {"items": [
        {"id": row["id"], "email": row["email"], "role": row["role"], "client_id": row["client_id"],
         "expires_at": row["expires_at"].isoformat() if row["expires_at"] else None,
         "accepted_at": row["accepted_at"].isoformat() if row["accepted_at"] else None,
         "created_at": row["created_at"].isoformat() if row["created_at"] else None}
        for row in rows
    ]}


@router.post("/users/invites", status_code=201)
async def create_invite(body: InviteCreate, request: Request, actor: User = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    client_id = _scope(actor, body)
    email = body.email.lower()
    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("That email already has an account.")
    token = secrets.token_urlsafe(32)
    invite_id = uuid.uuid4()
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    from sqlalchemy import text
    await db.execute(text(
        "INSERT INTO member_invites (id, email, role, client_id, token_hash, invited_by, expires_at) "
        "VALUES (:id, :email, :role, :client_id, :token_hash, :invited_by, :expires)"
    ), {
        "id": invite_id, "email": email, "role": body.role, "client_id": client_id,
        "token_hash": _hash(token), "invited_by": str(actor.id), "expires": expires,
    })
    await db.commit()
    origin = str(request.base_url).rstrip("/")
    link = f"{origin}/#/accept-invite?token={token}"
    emailed = False
    try:
        from services.shared.mailer import any_mail_configured, send_mail
        if any_mail_configured():
            send_mail([email], "You are invited to Baseline",
                      f"You have been invited as {body.role}. Open this link to choose a password:\n{link}\n")
            emailed = True
    except Exception:
        emailed = False
    return {"id": str(invite_id), "email": email, "role": body.role, "client_id": client_id,
            "expires_at": expires.isoformat(), "emailed": emailed, "accept_url": link, "token": token}


@router.delete("/users/invites/{invite_id}", status_code=204)
async def revoke_invite(invite_id: str, actor: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if actor.role not in (RoleEnum.PLATFORM_ADMIN, RoleEnum.CLIENT_ADMIN):
        raise AuthorizationError("Only an administrator can revoke an invite.")
    from sqlalchemy import text
    await db.execute(text("DELETE FROM member_invites WHERE id = :id AND accepted_at IS NULL"), {"id": invite_id})
    await db.commit()


@router.post("/auth/invites/accept")
async def accept_invite(body: InviteAccept, db: AsyncSession = Depends(get_db)):
    rls.set_system_request()
    from sqlalchemy import text
    await db.execute(text("SELECT set_config('app.rls_context', 'system', true)"))
    row = (await db.execute(text(
        "SELECT id, email, role, client_id::text AS client_id, expires_at, accepted_at "
        "FROM member_invites WHERE token_hash = :token"
    ), {"token": _hash(body.token)})).mappings().first()
    if row is None:
        raise NotFoundError(resource="Invite")
    if row["accepted_at"] is not None:
        raise ValidationError("This invite has already been used.")
    expires = row["expires_at"]
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise ValidationError("This invite has expired.")
    email = row["email"]
    if (await db.execute(select(User).where(User.email == email))).scalar_one_or_none():
        raise ConflictError("That email already has an account.")
    user = User(
        email=email,
        hashed_password=hash_password(body.password),
        must_change_password=False,
        full_name=(body.full_name or "").strip() or None,
        role=RoleEnum(row["role"]),
        client_id=uuid.UUID(row["client_id"]) if row["client_id"] else None,
        is_active=True,
        mfa_enabled=False,
    )
    db.add(user)
    await db.execute(text("UPDATE member_invites SET accepted_at = now() WHERE id = :id"), {"id": row["id"]})
    await db.commit()
    return {"email": email, "role": row["role"]}
