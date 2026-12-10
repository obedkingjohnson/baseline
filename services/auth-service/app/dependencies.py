"""FastAPI dependencies for auth-service."""

from typing import Annotated
from uuid import UUID

import redis.asyncio as redis
from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.config import settings
from services.shared import rls
from app.database import async_session_factory
from app.models.user import RoleEnum, User
from services.shared.security import verify_token
from services.shared.utils.exceptions import AuthenticationError, AuthorizationError

# ---------------------------------------------------------------------------
# Redis
# ---------------------------------------------------------------------------

_redis_pool: redis.Redis | None = None


async def get_redis() -> redis.Redis:
    """Return (and cache) a shared async Redis client."""
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = redis.from_url(
            settings.session_redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
    return _redis_pool


# ---------------------------------------------------------------------------
# DB session
# ---------------------------------------------------------------------------

async def get_db() -> AsyncSession:
    """Yield an async database session."""
    async with async_session_factory() as session:
        yield session


# ---------------------------------------------------------------------------
# Current user extraction from JWT
# ---------------------------------------------------------------------------

security = HTTPBearer(auto_error=False)


async def get_current_user(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
        db: Annotated[AsyncSession, Depends(get_db)],
        x_tenant_id: Annotated[str | None, Header()] = None,
) -> User:
    """Extract and validate the current user from the Authorization header.
    Verifies token, then checks role against database to detect permission changes.
    """
    if credentials is None:
        raise AuthenticationError("Authentication required.")

    token = credentials.credentials
    try:
        payload = verify_token(token, settings.secret_key)
    except ValueError as exc:
        raise AuthenticationError(str(exc)) from exc

    if payload.get("type") != "access":
        raise AuthenticationError("Invalid token type.")

    from services.shared.token_denylist import is_revoked

    if await is_revoked(settings, payload.get("jti"), payload.get("sub"), payload.get("iat"),
                            payload.get("client_id")):
        raise AuthenticationError("Token has been revoked.")

    user_id = payload.get("sub")
    token_role = payload.get("role")

    if not user_id:
        raise AuthenticationError("Invalid token payload.")

    # Fetch real user from DB
    try:
        user_uuid = UUID(user_id)
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Invalid token payload.") from exc
    # RLS: this request's transactions run as the token's tenant (or as a
    # platform administrator). The lookup below is itself tenant-scoped.
    # The caller's own row is read as a trusted lookup by the id in the
    # verified token: a user without a client (platform admin, unassigned
    # auditor) is otherwise hidden by RLS. The transaction is then closed so
    # everything after this runs under the caller's tenant context.
    rls.set_system_request()
    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    await db.commit()
    rls.set_request_context(payload.get("client_id"), token_role)

    if not user or not user.is_active:
        raise AuthenticationError("User not found or inactive.")
    # Only platform administrators and auditors may exist without a client.
    if user.client_id is None and user.role not in (RoleEnum.PLATFORM_ADMIN, RoleEnum.AUDITOR):
        raise AuthenticationError("This account is not assigned to a client.")

    # If role in token no longer matches DB, force re-login
    if user.role.value != token_role or str(user.client_id or "") != str(payload.get("client_id") or ""):
        raise AuthenticationError(
            "Session invalid. Your permissions have changed. Please sign in again."
        )

    # NOTE: the X-Tenant-Id header is deliberately ignored. Overwriting
    # user.client_id from a client-supplied header let any user act inside
    # another tenant, and because `user` is an attached ORM instance the
    # change could be persisted by a later commit in the same request.
    del x_tenant_id

    # FR-U-005: a custom role narrows what this user may do. The live DB
    # assignment is used, so a changed role applies without re-login.
    if user.custom_role is not None and request is not None:
        from services.shared.permissions import allowed

        if not allowed(user.custom_role.permissions or [], request.method, request.url.path):
            raise AuthorizationError("Your role does not include this permission.")

    return user


# ---------------------------------------------------------------------------
# Role-based access control dependencies
# ---------------------------------------------------------------------------

async def require_platform_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require platform_admin role."""
    if current_user.role != RoleEnum.PLATFORM_ADMIN:
        raise AuthorizationError("Platform admin access required.")
    return current_user


async def require_client_admin_or_above(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require client_admin or platform_admin role."""
    if current_user.role not in (RoleEnum.CLIENT_ADMIN, RoleEnum.PLATFORM_ADMIN):
        raise AuthorizationError("Client admin or higher access required.")
    return current_user


async def require_operator_or_above(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require operator, client_admin, or platform_admin role."""
    if current_user.role not in (
        RoleEnum.OPERATOR,
        RoleEnum.CLIENT_ADMIN,
        RoleEnum.PLATFORM_ADMIN,
    ):
        raise AuthorizationError("Operator or higher access required.")
    return current_user


async def require_authenticated(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require any authenticated user."""
    return current_user
