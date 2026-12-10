"""Core authentication business logic."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import redis.asyncio as redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.user import User
from services.shared.security import (
    decrypt_secret_v2,
    encrypt_secret_v2,
    is_legacy_encrypted,
    create_access_token,
    create_refresh_token,
    decrypt_totp_secret,
    hash_password,
    verify_password,
    verify_token,
    verify_totp,
)
from services.shared.utils.exceptions import AuthenticationError


_DUMMY_HASH = hash_password("not-a-real-password-used-for-timing-only")

CLIENT_DEACTIVATED_MESSAGE = (
    "Your organisation's access to Baseline has been deactivated. Contact your Baseline administrator."
)


async def ensure_client_active(session: AsyncSession, user: User) -> None:
    """Refuse a session to anyone whose client is deactivated (client data retention)."""
    from services.shared.client_retention import client_is_active

    if user.client_id and not await client_is_active(session, str(user.client_id)):
        raise AuthenticationError(CLIENT_DEACTIVATED_MESSAGE)


async def authenticate_user(
    session: AsyncSession,
    email: str,
    password: str,
) -> User | None:
    """Verify user credentials.

    Args:
        session: Async SQLAlchemy session.
        email: User email address.
        password: Plain-text password to verify.

    Returns:
        User instance if credentials are valid, None otherwise.
    """
    result = await session.execute(select(User).where(func.lower(User.email) == email.lower()))
    user = result.scalar_one_or_none()

    if user is None:
        # Spend comparable time so response timing does not reveal
        # whether the account exists.
        verify_password(password, _DUMMY_HASH)
        return None

    if not user.is_active:
        return None

    if not verify_password(password, user.hashed_password):
        return None

    return user


def initiate_mfa(user: User) -> str:
    """Create a short-lived temp token for MFA verification.

    Args:
        user: Authenticated user awaiting MFA.

    Returns:
        Short-lived JWT temp token.
    """
    expires_delta = timedelta(minutes=settings.mfa_temp_token_expire_minutes)
    token = create_access_token(
        data={
            "sub": str(user.id),
            "email": user.email,
            "type": "mfa_challenge",
            "jti": str(uuid4()),
        },
        secret_key=settings.secret_key,
        expires_delta=expires_delta,
    )
    return token


def create_tokens(user: User, secret_key: str, issued_at: float | None = None) -> dict[str, str]:
    """Generate a full JWT access + refresh token pair for a user.

    Args:
        user: Authenticated user.
        secret_key: Secret key for signing.

    Returns:
        Dict with access_token, refresh_token, token_type.
    """
    from app.services import policy

    access_expires = policy.access_token_lifetime()

    token_payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role.value if user.role else None,
        "client_id": str(user.client_id) if user.client_id else None,
        "jti": str(uuid4()),
        "iss": "baseline-jwt-key",
    }
    role = getattr(user, "custom_role", None)
    if role is not None:
        token_payload["perms"] = sorted(role.permissions or [])

    access_token = create_access_token(
        data=token_payload,
        secret_key=secret_key,
        expires_delta=access_expires,
        issued_at=issued_at,
    )
    refresh_token = create_refresh_token(
        data={"sub": str(user.id)},
        secret_key=secret_key,
        expires_delta=policy.session_timeout(),
        issued_at=issued_at,
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


async def complete_mfa(
    session: AsyncSession,
    temp_token: str,
    totp_code: str,
    secret_key: str,
    redis_client: redis.Redis | None = None,
) -> dict[str, str]:
    """Verify MFA TOTP code and issue full JWT tokens.

    Args:
        session: Async SQLAlchemy session.
        temp_token: Short-lived JWT from initiate_mfa.
        totp_code: 6-digit TOTP code from user.
        secret_key: Secret key for JWT verification and signing.

    Returns:
        Dict with access_token, refresh_token, token_type.

    Raises:
        AuthenticationError: If temp token is invalid, expired, or TOTP is wrong.
    """
    try:
        payload = verify_token(temp_token, secret_key)
    except ValueError as exc:
        raise AuthenticationError("Your sign-in session has expired. Please log in again.") from exc

    if payload.get("type") != "mfa_challenge":
        raise AuthenticationError("Invalid token type.")

    user_id = payload.get("sub")
    if not user_id:
        raise AuthenticationError("Invalid token payload.")

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise AuthenticationError("User not found or deactivated.")

    if not user.mfa_enabled or not user.mfa_secret_encrypted:
        raise AuthenticationError("MFA is not enabled for this user.")

    # Decrypt and verify TOTP (legacy ciphertexts are re-encrypted)
    decrypted_secret = decrypt_mfa_secret(user.mfa_secret_encrypted)
    if is_legacy_encrypted(user.mfa_secret_encrypted):
        user.mfa_secret_encrypted = encrypt_mfa_secret(decrypted_secret)
    if not verify_totp(decrypted_secret, totp_code):
        raise AuthenticationError("Invalid MFA code.")
    if redis_client is not None and not await consume_totp(redis_client, str(user.id), totp_code):
        raise AuthenticationError("This MFA code has already been used. Wait for the next code.")

    await ensure_client_active(session, user)

    # Update last_login
    user.last_login = datetime.now(timezone.utc)
    await session.commit()

    return create_tokens(user, secret_key)


async def revoke_token(
    redis_client: redis.Redis,
    jti: str,
    expire_seconds: int,
) -> None:
    """Add a token JTI to the Redis denylist.

    Args:
        redis_client: Async Redis client.
        jti: Token unique identifier (JWT ID).
        expire_seconds: TTL for the denylist entry (match token expiry).
    """
    key = f"{settings.token_denylist_prefix}:{jti}"
    await redis_client.setex(key, expire_seconds, "revoked")


def _mfa_key() -> str:
    # MFA_ENCRYPTION_KEY is separate from the JWT signing key. Startup
    # validation requires it outside test/dev environments.
    return settings.mfa_encryption_key or settings.secret_key


def encrypt_mfa_secret(raw_secret: str) -> str:
    """Encrypt a raw TOTP secret for storage (AES-256-GCM, "v2:" prefix)."""
    return encrypt_secret_v2(raw_secret, _mfa_key())


def decrypt_mfa_secret(encrypted_secret: str) -> str:
    """Decrypt a stored TOTP secret.

    v2 values use MFA_ENCRYPTION_KEY. Legacy Fernet values were encrypted
    with the JWT key; they are still readable so existing enrolments keep
    working, and callers re-encrypt them on next use.
    """
    if is_legacy_encrypted(encrypted_secret):
        return decrypt_totp_secret(
            encrypted_secret, settings.legacy_mfa_encryption_key or settings.secret_key
        )
    return decrypt_secret_v2(encrypted_secret, _mfa_key())


# ---------------------------------------------------------------------------
# TOTP replay guard, login throttling, refresh rotation
# ---------------------------------------------------------------------------

async def consume_totp(redis_client: redis.Redis, user_id: str, code: str) -> bool:
    """Return False when this code was already used by this user (90 s window)."""
    try:
        return bool(await redis_client.set(f"auth:totp:{user_id}:{code}", "1", nx=True, ex=90))
    except Exception:
        return True


def _throttle_keys(email: str, ip: str | None) -> list[tuple[str, int]]:
    keys = [(f"auth:loginfail:acct:{email.lower()}", settings.login_max_failures_per_account)]
    if ip:
        keys.append((f"auth:loginfail:ip:{ip}", settings.login_max_failures_per_ip))
    return keys


async def login_is_throttled(redis_client: redis.Redis, email: str, ip: str | None) -> bool:
    try:
        for key, limit in _throttle_keys(email, ip):
            value = await redis_client.get(key)
            if value is not None and int(value) >= limit:
                return True
    except Exception:
        return False
    return False


async def record_login_failure(redis_client: redis.Redis, email: str, ip: str | None) -> None:
    try:
        for key, _ in _throttle_keys(email, ip):
            count = await redis_client.incr(key)
            if count == 1:
                await redis_client.expire(key, settings.login_failure_window_seconds)
    except Exception:
        pass


async def clear_login_failures(redis_client: redis.Redis, email: str) -> None:
    try:
        await redis_client.delete(f"auth:loginfail:acct:{email.lower()}")
    except Exception:
        pass


async def consume_refresh_jti(redis_client: redis.Redis, jti: str, ttl_seconds: int) -> bool:
    """Mark a refresh token as used. False means it was already used (replay)."""
    return bool(
        await redis_client.set(f"auth:refresh:used:{jti}", "1", nx=True, ex=max(ttl_seconds, 1))
    )
