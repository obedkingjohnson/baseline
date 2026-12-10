"""Authentication router  -  login, MFA, refresh, logout, password, MFA setup."""

from datetime import datetime, timedelta, timezone
from typing import Annotated

import base64
import hashlib
import hmac
import json
import secrets

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import time
import urllib.parse

import httpx
from fastapi.responses import RedirectResponse

from app.config import settings
from services.shared import rls
from app.database import get_db
from app.dependencies import get_current_user, get_redis
from app.models.audit import AuditAction
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    SSOExchangeRequest,
    MFADisableRequest,
    MFASetupResponse,
    MFAVerifyRequest,
    MFACodeRequest,
    MFAVerifyResponse,
    PasswordChangeRequest,
    TokenRefreshRequest,
    TokenResponse,
)
from app.services.audit_service import write_audit_event
from app.services.auth_service import (
    authenticate_user,
    clear_login_failures,
    consume_refresh_jti,
    consume_totp,
    login_is_throttled,
    record_login_failure,
    complete_mfa,
    create_tokens,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    initiate_mfa,
    revoke_token,
)
from services.shared.security import (
    generate_mfa_qr_uri,
    generate_totp_secret,
    hash_password,
    verify_password,
    verify_token,
    verify_totp,
)
from services.shared.utils.exceptions import AuthenticationError, ValidationError

router = APIRouter(prefix="/auth", tags=["Authentication"])


# ---------------------------------------------------------------------------
# Onboarding token helpers
# ---------------------------------------------------------------------------
# A separate, short-lived token type from both real session tokens and the
# existing MFA temp_token. Minted right after identity is confirmed
# (password match or SSO), whenever the user still has a forced onboarding
# step (set password, and/or set up MFA) ahead of them. Carries `purpose:
# "onboarding"` so it's never mistaken for  -  or accepted in place of  -  a
# real access token by any other endpoint.
ONBOARDING_TOKEN_EXPIRE_MINUTES = 15
MIN_PASSWORD_LENGTH = 12


def _create_onboarding_token(user: User) -> str:
    # Minted directly with jose here rather than the imported
    # create_access_token  -  that helper is imported but never actually
    # called anywhere in this file, so its real parameter signature
    # isn't confirmed. jwt.encode's signature is simple and certain.
    from jose import jwt as _jose_jwt

    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "purpose": "onboarding",
        "type": "onboarding",
        "iat": now,
        "exp": now + timedelta(minutes=ONBOARDING_TOKEN_EXPIRE_MINUTES),
    }
    return _jose_jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


async def _verify_onboarding_token(token: str, db: AsyncSession) -> User:
    try:
        payload = verify_token(token, settings.secret_key)
    except Exception as exc:
        raise AuthenticationError("Your session has expired. Please log in again.") from exc

    if payload.get("purpose") != "onboarding" or not payload.get("sub"):
        raise AuthenticationError("Invalid onboarding session. Please log in again.")

    result = await db.execute(select(User).where(User.id == payload["sub"]))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthenticationError("User not found or deactivated.")
    return user


def _password_rules() -> dict:
    """The live password rules, so the set-password screen can check them."""
    from app.services import policy

    p = policy.current(policy.PASSWORD_KEY)
    return {k: p.get(k) for k in ("min_length", "require_upper", "require_lower", "require_digit", "require_symbol")}


def _next_onboarding_step(user: User) -> str | None:
    """Returns the next forced step for this user, or None if fully onboarded."""
    from app.services import policy

    if user.must_change_password or policy.password_expired(user):
        return "set_password"
    if not user.mfa_enabled:
        return "mfa_setup"
    return None


# ---------------------------------------------------------------------------
# POST /auth/login
# ---------------------------------------------------------------------------

def _client_ip(request: Request) -> str | None:
    # nginx sets X-Real-IP; Kong forwards it. Fall back to the socket peer.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else None)


@router.post(
    "/login",
    status_code=status.HTTP_200_OK,
    summary="Authenticate user",
    description="Verify email/password. Returns onboarding info if setup is incomplete, a temp token for MFA verification, or full tokens.",
)
async def login(
        request: Request,
        body: LoginRequest,
        db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    redis_client = await get_redis()
    ip = _client_ip(request)
    if await login_is_throttled(redis_client, body.email, ip):
        await write_audit_event(
            db, action=AuditAction.LOGIN, actor=None, request=request,
            resource_type="session", details={"status": "failure", "reason": "throttled"},
            user_email=body.email,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-in attempts. Please wait 15 minutes and try again.",
            headers={"Retry-After": str(settings.login_failure_window_seconds)},
        )

    user = await authenticate_user(db, body.email, body.password)
    if user is None:
        await record_login_failure(redis_client, body.email, ip)
        existing_result = await db.execute(select(User).where(User.email == body.email.lower()))
        existing_user = existing_result.scalar_one_or_none()
        await write_audit_event(
            db,
            action=AuditAction.LOGIN,
            actor=existing_user,
            request=request,
            resource_type="session",
            details={"status": "failure", "reason": "invalid_credentials"},
            user_email=body.email,
            tenant_id=existing_user.client_id if existing_user else None,
        )
        raise AuthenticationError("Invalid email or password.")

    from app.services.auth_service import ensure_client_active

    await ensure_client_active(db, user)
    await clear_login_failures(redis_client, body.email)
    user.last_login = datetime.now(timezone.utc)
    await db.commit()
    await write_audit_event(
        db,
        action=AuditAction.LOGIN,
        actor=user,
        request=request,
        resource_type="session",
        details={"status": "success", "stage": "password"},
    )

    # Forced onboarding: set password and/or set up MFA before any real
    # session is issued.
    next_step = _next_onboarding_step(user)
    if next_step:
        return {
            "mfa_required": False,
            "onboarding_required": True,
            "next_step": next_step,
            "onboarding_token": _create_onboarding_token(user),
            "password_policy": _password_rules(),
            "token_type": "bearer",
        }

    # MFA is mandatory for every account (BRD), so a fully onboarded user
    # always gets an MFA challenge here.
    temp_token = initiate_mfa(user)
    return {
        "mfa_required": True,
        "onboarding_required": False,
        "temp_token": temp_token,
        "token_type": "bearer",
    }


# ---------------------------------------------------------------------------
# Onboarding flow  -  forced first-login steps
# ---------------------------------------------------------------------------
# Separate from the existing authenticated /change-password and /mfa/setup
# endpoints below (which a normal logged-in user calls voluntarily). These
# three take the short-lived onboarding_token explicitly in the request
# body rather than via Authorization/get_current_user, since the caller
# has no real session yet at this point.

from pydantic import BaseModel


class SetPasswordRequest(BaseModel):
    onboarding_token: str
    new_password: str


class OnboardingMfaSetupRequest(BaseModel):
    onboarding_token: str


class OnboardingMfaVerifyRequest(BaseModel):
    onboarding_token: str
    totp_code: str


@router.post(
    "/onboarding/set-password",
    status_code=status.HTTP_200_OK,
    summary="Set password (forced onboarding step)",
    description="First forced step for any account that hasn't set its own password yet  -  whether newly created or SSO-provisioned. Clears must_change_password, then reports whether MFA setup is still needed.",
)
async def onboarding_set_password(
        body: SetPasswordRequest,
        db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    user = await _verify_onboarding_token(body.onboarding_token, db)

    from app.services import policy

    policy.check_password(body.new_password)
    if verify_password(body.new_password, user.hashed_password):
        raise ValidationError("Choose a new password, not the temporary or previous one.")

    user.hashed_password = hash_password(body.new_password)
    user.must_change_password = False
    user.password_changed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(user)

    next_step = _next_onboarding_step(user)
    if next_step:
        return {
            "onboarding_required": True,
            "next_step": next_step,
            "onboarding_token": _create_onboarding_token(user),
            "password_policy": _password_rules(),
        }

    # MFA is already enrolled (admin password reset or policy expiry). Setting
    # a password proves knowledge of the password only, so the user must
    # still pass the normal MFA challenge before any session is issued.
    return {
        "onboarding_required": False,
        "mfa_required": True,
        "temp_token": initiate_mfa(user),
        "token_type": "bearer",
    }


@router.post(
    "/onboarding/mfa-setup",
    status_code=status.HTTP_200_OK,
    summary="Begin MFA setup (forced onboarding step)",
    description="Generates a new TOTP secret and QR URI, using the onboarding_token instead of a real session.",
)
async def onboarding_mfa_setup(
        body: OnboardingMfaSetupRequest,
        db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    user = await _verify_onboarding_token(body.onboarding_token, db)
    if user.mfa_enabled:
        # Never let an onboarding token replace an enrolled MFA secret.
        raise AuthenticationError("MFA is already set up. Sign in and verify with your authenticator.")

    raw_secret = generate_totp_secret()
    qr_uri = generate_mfa_qr_uri(
        secret=raw_secret,
        user_email=user.email,
        issuer=settings.mfa_totp_issuer,
    )
    user.mfa_secret_encrypted = encrypt_mfa_secret(raw_secret)
    await db.commit()

    return {"secret": raw_secret, "qr_uri": qr_uri}


@router.post(
    "/onboarding/mfa-verify",
    status_code=status.HTTP_200_OK,
    summary="Complete MFA setup (forced onboarding step)",
    description="Verifies the first TOTP code, enables MFA, and  -  onboarding now complete  -  issues real session tokens.",
)
async def onboarding_mfa_verify(
        body: OnboardingMfaVerifyRequest,
        db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    user = await _verify_onboarding_token(body.onboarding_token, db)
    if user.mfa_enabled:
        # Never let an onboarding token replace an enrolled MFA secret.
        raise AuthenticationError("MFA is already set up. Sign in and verify with your authenticator.")

    if not user.mfa_secret_encrypted:
        raise ValidationError("MFA setup has not been initiated.")

    decrypted_secret = decrypt_mfa_secret(user.mfa_secret_encrypted)
    if not verify_totp(decrypted_secret, body.totp_code):
        raise AuthenticationError("Invalid TOTP code. Please try again.")
    if not await consume_totp(await get_redis(), str(user.id), body.totp_code):
        raise AuthenticationError("This MFA code has already been used. Wait for the next code.")

    user.mfa_enabled = True
    await db.commit()
    await db.refresh(user)

    # Onboarding fully complete (password set + MFA enabled)  -  issue a
    # real session, same as a normal successful login.
    from app.services.auth_service import ensure_client_active

    await ensure_client_active(db, user)
    tokens = create_tokens(user, settings.secret_key)
    return {
        "access_token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
        "token_type": tokens["token_type"],
    }


# ---------------------------------------------------------------------------
# POST /auth/mfa
# ---------------------------------------------------------------------------

@router.post(
    "/mfa",
    response_model=MFAVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify MFA TOTP code",
    description="Complete MFA flow by verifying the 6-digit TOTP code with the temp token.",
)
async def verify_mfa(
        request: Request,
        body: MFAVerifyRequest,
        db: Annotated[AsyncSession, Depends(get_db)],
) -> MFAVerifyResponse:
    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    try:
        temp_payload = verify_token(body.temp_token, settings.secret_key)
    except ValueError as exc:
        raise AuthenticationError("Your sign-in session has expired. Please log in again.") from exc
    tokens = await complete_mfa(
        session=db,
        temp_token=body.temp_token,
        totp_code=body.totp_code,
        secret_key=settings.secret_key,
        redis_client=await get_redis(),
    )
    user_result = await db.execute(select(User).where(User.id == temp_payload.get("sub")))
    mfa_user = user_result.scalar_one_or_none()
    if mfa_user:
        await write_audit_event(
            db, action=AuditAction.MFA_VERIFY, actor=mfa_user, request=request,
            resource_type="session", details={"status": "success"},
        )
    return MFAVerifyResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type=tokens["token_type"],
    )


# ---------------------------------------------------------------------------
# POST /auth/refresh
# ---------------------------------------------------------------------------

@router.post(
    "/refresh",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Refresh access token",
    description="Exchange a valid refresh token for a new access token pair.",
)
async def refresh_token_endpoint(
        request: Request,
        db: Annotated[AsyncSession, Depends(get_db)],
        body: TokenRefreshRequest | None = None,
) -> TokenResponse:
    from app import refresh_cookie

    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    raw_token = refresh_cookie.from_request(request, body.refresh_token if body else None)
    if not raw_token:
        raise AuthenticationError("Invalid refresh token.")
    # Verify refresh token
    try:
        payload = verify_token(raw_token, settings.secret_key)
    except ValueError as exc:
        raise AuthenticationError("Invalid refresh token.") from exc
    # Only genuine refresh tokens may be exchanged. Accepting any token with a
    # "sub" claim let an MFA challenge or onboarding token be swapped for a
    # full session, bypassing MFA.
    if payload.get("type") != "refresh" or "sub" not in payload:
        raise AuthenticationError("Invalid refresh token.")

    user_id = payload.get("sub")
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise AuthenticationError("User not found or deactivated.")

    from services.shared.token_denylist import is_revoked

    if await is_revoked(settings, None, str(user.id), payload.get("iat")):
        raise AuthenticationError("Your session was ended by an administrator. Please sign in again.")

    # A refresh token never outlives the current session timeout, even one
    # issued before an administrator shortened it in Settings > Security.
    from app.services import policy

    issued = float(payload.get("iat") or 0)
    if time.time() - issued > policy.session_timeout().total_seconds():
        raise AuthenticationError("Your session has timed out. Please sign in again.")

    # Rotation: each refresh token is single use. A second use means the
    # token was copied, so it is rejected.
    jti = payload.get("jti")
    ttl = int(payload.get("exp", time.time()) - time.time())
    if not jti or not await consume_refresh_jti(await get_redis(), jti, ttl):
        raise AuthenticationError("Refresh token has already been used. Please sign in again.")

    from app.services.auth_service import ensure_client_active

    await ensure_client_active(db, user)
    tokens = create_tokens(user, settings.secret_key)
    return TokenResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type=tokens["token_type"],
    )


# ---------------------------------------------------------------------------
# POST /auth/logout
# ---------------------------------------------------------------------------

@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Logout user",
    description="Revoke the current access token by adding its JTI to the Redis denylist.",
)
async def logout(
        request: Request,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
        body: LogoutRequest | None = None,
        credentials: Annotated[str | None, Header(alias="Authorization")] = None,
) -> None:
    redis_client = await get_redis()
    tokens_to_revoke = []
    if credentials and credentials.startswith("Bearer "):
        tokens_to_revoke.append(credentials[7:])
    from app import refresh_cookie

    try:
        rt = refresh_cookie.from_request(request, body.refresh_token if body else None)
    except HTTPException:
        rt = None  # no CSRF header: still sign out, the cookie is cleared below
    if rt:
        tokens_to_revoke.append(rt)
    for token in tokens_to_revoke:
        try:
            payload = verify_token(token, settings.secret_key)
        except ValueError:
            continue
        if payload.get("type") == "refresh" and payload.get("sub") != str(current_user.id):
            continue
        jti = payload.get("jti")
        ttl = int(payload.get("exp", 0) - time.time())
        if jti and ttl > 0:
            await revoke_token(redis_client, jti, ttl)
            if payload.get("type") == "refresh":
                await consume_refresh_jti(redis_client, jti, ttl)

    await write_audit_event(
        db, action=AuditAction.LOGOUT, actor=current_user, request=request,
        resource_type="session", details={"status": "success"},
    )


# ---------------------------------------------------------------------------
# GET /auth/me
# ---------------------------------------------------------------------------

@router.get(
    "/me",
    response_model=dict,
    status_code=status.HTTP_200_OK,
    summary="Get current user",
    description="Return the current authenticated user's claims from the JWT.",
)
async def get_me(
        current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    from app.services import policy

    return {
        "id": str(current_user.id),
        "email": current_user.email,
        "full_name": current_user.full_name,
        "role": current_user.role.value if current_user.role else None,
        "client_id": str(current_user.client_id) if current_user.client_id else None,
        # The browser signs the user out after this long without activity.
        "session_timeout_minutes": int(policy.session_timeout().total_seconds() // 60),
    }


# ---------------------------------------------------------------------------
# PUT /auth/change-password
# ---------------------------------------------------------------------------

@router.put(
    "/change-password",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Change password",
    description="Verify old password and update to a new password. Every other session "
                "for this user is signed out, and a fresh token pair is returned for this one.",
)
async def change_password(
        request: Request,
        body: PasswordChangeRequest,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    # Fetch full user record (current_user from token has no password hash)
    result = await db.execute(select(User).where(User.id == current_user.id))
    user = result.scalar_one_or_none()
    if user is None:
        raise AuthenticationError("User not found.")

    if not verify_password(body.old_password, user.hashed_password):
        raise ValidationError("Current password is incorrect.")
    from app.services import policy

    policy.check_password(body.new_password)
    if body.new_password == body.old_password:
        raise ValidationError("The new password must be different from the current one.")

    user.hashed_password = hash_password(body.new_password)
    user.password_changed_at = datetime.now(timezone.utc)
    await db.commit()
    await write_audit_event(
        db, action=AuditAction.UPDATE, actor=user, request=request,
        resource_type="password", resource_id=str(user.id),
        details={"field": "password", "status": "success"},
    )
    # Sign out every existing session (other devices and stolen tokens),
    # then hand this browser a new pair issued after the cutoff.
    from services.shared.token_denylist import revoke_user_sessions

    from app.services.auth_service import ensure_client_active

    await ensure_client_active(db, user)
    cutoff = await revoke_user_sessions(await get_redis(), str(user.id))
    # A token minted in the same millisecond as the cutoff is treated as
    # already revoked. This replacement session is the one that stays.
    tokens = create_tokens(user, settings.secret_key, issued_at=cutoff + 0.001)
    return TokenResponse(
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_type=tokens["token_type"],
    )


# ---------------------------------------------------------------------------
# POST /auth/mfa/setup
# ---------------------------------------------------------------------------

@router.post(
    "/mfa/setup",
    response_model=MFASetupResponse,
    status_code=status.HTTP_200_OK,
    summary="Setup MFA",
    description="Generate a new TOTP secret and QR URI for MFA enrollment. Returns secret for backup.",
)
async def mfa_setup(
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> MFASetupResponse:
    result = await db.execute(select(User).where(User.id == current_user.id))
    user = result.scalar_one_or_none()
    if user is None:
        raise AuthenticationError("User not found.")

    if user.mfa_enabled:
        raise ValidationError("MFA is already enabled. Disable it first to re-enroll.")

    raw_secret = generate_totp_secret()
    qr_uri = generate_mfa_qr_uri(
        secret=raw_secret,
        user_email=user.email,
        issuer=settings.mfa_totp_issuer,
    )

    # Store encrypted secret (not yet enabled  -  user must verify first)
    user.mfa_secret_encrypted = encrypt_mfa_secret(raw_secret)
    await db.commit()

    return MFASetupResponse(secret=raw_secret, qr_uri=qr_uri)


# ---------------------------------------------------------------------------
# POST /auth/mfa/verify-setup
# ---------------------------------------------------------------------------

@router.post(
    "/mfa/verify-setup",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Verify MFA setup",
    description="Verify the first TOTP code to confirm MFA enrollment and enable MFA.",
)
async def mfa_verify_setup(
        request: Request,
        body: MFACodeRequest,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    result = await db.execute(select(User).where(User.id == current_user.id))
    user = result.scalar_one_or_none()
    if user is None:
        raise AuthenticationError("User not found.")

    if not user.mfa_secret_encrypted:
        raise ValidationError("MFA setup has not been initiated.")

    decrypted_secret = decrypt_mfa_secret(user.mfa_secret_encrypted)
    if not verify_totp(decrypted_secret, body.totp_code):
        raise ValidationError("Invalid TOTP code. Please try again.")
    if not await consume_totp(await get_redis(), str(user.id), body.totp_code):
        raise ValidationError("This MFA code has already been used. Wait for the next code.")

    user.mfa_enabled = True
    await db.commit()
    await write_audit_event(
        db, action=AuditAction.MFA_VERIFY, actor=user, request=request,
        resource_type="mfa", resource_id=str(user.id),
        details={"status": "enabled"},
    )


# ---------------------------------------------------------------------------
# POST /auth/mfa/disable
# ---------------------------------------------------------------------------

@router.post(
    "/mfa/disable",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Disable MFA",
    description="Disable MFA after password confirmation.",
)
async def mfa_disable(
        request: Request,
        body: MFADisableRequest,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    result = await db.execute(select(User).where(User.id == current_user.id))
    user = result.scalar_one_or_none()
    if user is None:
        raise AuthenticationError("User not found.")

    if not verify_password(body.password, user.hashed_password):
        raise ValidationError("Password confirmation failed.")
    if not user.mfa_secret_encrypted or not verify_totp(
        decrypt_mfa_secret(user.mfa_secret_encrypted), body.totp_code
    ):
        raise ValidationError("Invalid MFA code.")

    user.mfa_enabled = False
    user.mfa_secret_encrypted = None
    await db.commit()
    await write_audit_event(
        db, action=AuditAction.UPDATE, actor=user, request=request,
        resource_type="mfa", resource_id=str(user.id),
        details={"status": "disabled"},
    )


# ---------------------------------------------------------------------------
# Microsoft SSO (authorization code flow with state, nonce and PKCE)
# ---------------------------------------------------------------------------
# /microsoft/login stores a random state with its PKCE verifier in Redis
# and binds it to the browser with an httpOnly cookie. The callback only
# proceeds when the state exists, is unused, and matches the cookie, which
# blocks login CSRF. The callback never puts tokens in the URL: it stores
# the outcome under a one-time code that the SPA swaps at /sso/exchange.

SSO_STATE_COOKIE = "baseline_sso_state"


def _sso_enabled() -> bool:
    return bool(settings.MICROSOFT_CLIENT_ID and settings.MICROSOFT_TENANT_ID and settings.MICROSOFT_REDIRECT_URI)


def _sso_error(code: str) -> RedirectResponse:
    response = RedirectResponse(url=f"{settings.FRONTEND_URL}/#/login?error={code}")
    response.delete_cookie(SSO_STATE_COOKIE, path="/api/v1/auth")
    return response


@router.get(
    "/microsoft/login",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    summary="Initiate Microsoft SSO",
    description="Redirect user to Microsoft login page.",
)
async def microsoft_login() -> RedirectResponse:
    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    if not _sso_enabled():
        return _sso_error("sso_not_configured")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    redis_client = await get_redis()
    await redis_client.setex(
        f"auth:sso:state:{state}", settings.sso_state_ttl_seconds, json.dumps({"verifier": verifier, "nonce": nonce})
    )

    params = {
        "client_id": settings.MICROSOFT_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": settings.MICROSOFT_REDIRECT_URI,
        "scope": "openid profile email User.Read",
        "response_mode": "query",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    auth_url = (
        f"https://login.microsoftonline.com/{settings.MICROSOFT_TENANT_ID}"
        f"/oauth2/v2.0/authorize?{urllib.parse.urlencode(params)}"
    )
    response = RedirectResponse(url=auth_url)
    response.set_cookie(
        SSO_STATE_COOKIE, state, max_age=settings.sso_state_ttl_seconds,
        httponly=True, secure=settings.environment.lower() not in ("test", "development", "dev"),
        samesite="lax", path="/api/v1/auth",
    )
    return response


@router.get(
    "/microsoft/callback",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    summary="Microsoft SSO callback",
    description="Handle Microsoft redirect after authentication.",
)
async def microsoft_callback(
        request: Request,
        db: Annotated[AsyncSession, Depends(get_db)],
        code: str | None = None,
        state: str | None = None,
        error: str | None = None,
) -> RedirectResponse:
    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    if error or not code or not state:
        return _sso_error("sso_cancelled" if error else "sso_invalid_state")

    cookie_state = request.cookies.get(SSO_STATE_COOKIE)
    if not cookie_state or not hmac.compare_digest(cookie_state, state):
        return _sso_error("sso_invalid_state")
    redis_client = await get_redis()
    stored = await redis_client.getdel(f"auth:sso:state:{state}")
    if not stored:
        return _sso_error("sso_invalid_state")
    verifier = json.loads(stored)["verifier"]

    async with httpx.AsyncClient(timeout=15.0) as client:
        token_response = await client.post(
            f"https://login.microsoftonline.com/{settings.MICROSOFT_TENANT_ID}/oauth2/v2.0/token",
            data={
                "client_id": settings.MICROSOFT_CLIENT_ID,
                "client_secret": settings.MICROSOFT_CLIENT_SECRET,
                "code": code,
                "redirect_uri": settings.MICROSOFT_REDIRECT_URI,
                "grant_type": "authorization_code",
                "code_verifier": verifier,
            },
        )
        if token_response.status_code != 200:
            return _sso_error("sso_token_exchange_failed")
        ms_tokens = token_response.json()

        graph_response = await client.get(
            "https://graph.microsoft.com/v1.0/me",
            headers={"Authorization": f"Bearer {ms_tokens['access_token']}"},
        )
        if graph_response.status_code != 200:
            return _sso_error("sso_profile_fetch_failed")
        ms_user = graph_response.json()

    email = ms_user.get("mail") or ms_user.get("userPrincipalName")
    if not email:
        return _sso_error("sso_no_email")

    result = await db.execute(select(User).where(User.email == email.lower()))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        return _sso_error("unauthorized")

    user.last_login = datetime.now(timezone.utc)
    await db.commit()

    # Every SSO sign-in still goes through this app's onboarding and TOTP.
    next_step = _next_onboarding_step(user)
    if next_step:
        outcome = {"kind": "onboarding", "onboarding_token": _create_onboarding_token(user), "next_step": next_step}
    else:
        outcome = {"kind": "mfa", "temp_token": initiate_mfa(user)}

    one_time = secrets.token_urlsafe(32)
    await redis_client.setex(f"auth:sso:code:{one_time}", settings.sso_code_ttl_seconds, json.dumps(outcome))
    response = RedirectResponse(url=f"{settings.FRONTEND_URL}/#/sso-callback?code={one_time}")
    response.delete_cookie(SSO_STATE_COOKIE, path="/api/v1/auth")
    return response


@router.post(
    "/sso/exchange",
    status_code=status.HTTP_200_OK,
    summary="Exchange a one-time SSO code",
    description="Swap the one-time code from the SSO redirect for the onboarding or MFA step.",
)
async def sso_exchange(body: SSOExchangeRequest) -> dict:
    rls.set_system_request()  # unauthenticated step: trusted lookup by email/token
    redis_client = await get_redis()
    stored = await redis_client.getdel(f"auth:sso:code:{body.code}")
    if not stored:
        raise AuthenticationError("This sign-in link has expired. Please sign in again.")
    return json.loads(stored)


def _pkce() -> tuple[str, str, str, str]:
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return state, nonce, verifier, challenge


async def _finish_sso(db: AsyncSession, email: str) -> RedirectResponse:
    result = await db.execute(select(User).where(User.email == email.lower()))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        return _sso_error("unauthorized")
    user.last_login = datetime.now(timezone.utc)
    await db.commit()
    next_step = _next_onboarding_step(user)
    if next_step:
        outcome = {"kind": "onboarding", "onboarding_token": _create_onboarding_token(user), "next_step": next_step}
    else:
        outcome = {"kind": "mfa", "temp_token": initiate_mfa(user)}
    one_time = secrets.token_urlsafe(32)
    redis_client = await get_redis()
    await redis_client.setex(f"auth:sso:code:{one_time}", settings.sso_code_ttl_seconds, json.dumps(outcome))
    response = RedirectResponse(url=f"{settings.FRONTEND_URL}/#/sso-callback?code={one_time}")
    response.delete_cookie(SSO_STATE_COOKIE, path="/api/v1/auth")
    return response


@router.get("/oidc/login", status_code=status.HTTP_307_TEMPORARY_REDIRECT, summary="Start a generic OIDC sign-in")
async def oidc_login() -> RedirectResponse:
    rls.set_system_request()
    if not (settings.OIDC_ISSUER and settings.OIDC_CLIENT_ID and settings.OIDC_REDIRECT_URI):
        return _sso_error("sso_not_configured")
    from app.services.sso_extra import oidc_authorize_url
    state, nonce, verifier, challenge = _pkce()
    redis_client = await get_redis()
    await redis_client.setex(f"auth:sso:state:{state}", settings.sso_state_ttl_seconds, json.dumps({"verifier": verifier, "nonce": nonce}))
    url = oidc_authorize_url(
        issuer=settings.OIDC_ISSUER, client_id=settings.OIDC_CLIENT_ID, redirect_uri=settings.OIDC_REDIRECT_URI,
        state=state, nonce=nonce, challenge=challenge,
    )
    response = RedirectResponse(url=url)
    response.set_cookie(SSO_STATE_COOKIE, state, httponly=True, samesite="lax", path="/api/v1/auth", max_age=settings.sso_state_ttl_seconds)
    return response


@router.get("/oidc/callback", status_code=status.HTTP_307_TEMPORARY_REDIRECT, summary="Generic OIDC callback")
async def oidc_callback(request: Request, db: Annotated[AsyncSession, Depends(get_db)],
                        code: str | None = None, state: str | None = None, error: str | None = None) -> RedirectResponse:
    rls.set_system_request()
    if error or not code or not state:
        return _sso_error("sso_cancelled" if error else "sso_invalid_state")
    cookie_state = request.cookies.get(SSO_STATE_COOKIE)
    if not cookie_state or not hmac.compare_digest(cookie_state, state):
        return _sso_error("sso_invalid_state")
    redis_client = await get_redis()
    stored = await redis_client.getdel(f"auth:sso:state:{state}")
    if not stored:
        return _sso_error("sso_invalid_state")
    verifier = json.loads(stored)["verifier"]
    async with httpx.AsyncClient(timeout=15.0) as client:
        token_response = await client.post(settings.OIDC_ISSUER.rstrip("/") + "/token", data={
            "client_id": settings.OIDC_CLIENT_ID, "client_secret": settings.OIDC_CLIENT_SECRET,
            "code": code, "redirect_uri": settings.OIDC_REDIRECT_URI, "grant_type": "authorization_code",
            "code_verifier": verifier,
        })
        if token_response.status_code != 200:
            return _sso_error("sso_token_exchange_failed")
        profile = await client.get(settings.OIDC_ISSUER.rstrip("/") + "/userinfo", headers={
            "Authorization": f"Bearer {token_response.json().get('access_token', '')}",
        })
        if profile.status_code != 200:
            return _sso_error("sso_profile_fetch_failed")
    email = profile.json().get("email")
    if not email:
        return _sso_error("sso_no_email")
    return await _finish_sso(db, email)


@router.get("/saml/login", status_code=status.HTTP_307_TEMPORARY_REDIRECT, summary="Start a SAML sign-in")
async def saml_login() -> RedirectResponse:
    rls.set_system_request()
    if not (settings.SAML_IDP_SSO_URL and settings.SAML_SP_ENTITY_ID and settings.SAML_ACS_URL):
        return _sso_error("sso_not_configured")
    from app.services.sso_extra import saml_redirect_url
    url = saml_redirect_url(
        idp_url=settings.SAML_IDP_SSO_URL, entity_id=settings.SAML_SP_ENTITY_ID,
        acs_url=settings.SAML_ACS_URL, request_id="_" + secrets.token_hex(16),
    )
    return RedirectResponse(url=url)


@router.post("/saml/acs", status_code=status.HTTP_307_TEMPORARY_REDIRECT, summary="SAML assertion consumer")
async def saml_acs(db: Annotated[AsyncSession, Depends(get_db)],
                   SAMLResponse: Annotated[str, Form()] = "") -> RedirectResponse:
    rls.set_system_request()
    from app.services.sso_extra import saml_identity
    try:
        email = saml_identity(base64.b64decode(SAMLResponse), settings.SAML_IDP_CERT, settings.SAML_SP_ENTITY_ID)
    except Exception:
        return _sso_error("sso_invalid_state")
    return await _finish_sso(db, email)
