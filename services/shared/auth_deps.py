"""
Shared authorization dependencies for all microservices.

Every access token issued by auth-service already carries `sub` (user id),
`role`, and `client_id` claims (see auth-service/app/services/auth_service.py
create_tokens()). Services other than auth-service have no direct DB access
to the User table, so these dependencies trust the JWT claims directly
rather than re-querying a database  -  the same trust boundary Kong's JWT
plugin already relies on. A role or client-assignment change takes effect
on the user's next login/token refresh (access tokens are short-lived  - 
see SharedSettings.access_token_expire_minutes), which is a standard,
acceptable tradeoff for this kind of distributed-service architecture.

NOTE: this file deliberately does its own minimal JWT decode via `jose`
directly, rather than importing verify_token() from services.shared.security.
That module also imports pyotp/passlib/cryptography for MFA and password
hashing  -  concerns only auth-service actually has. Importing it from every
service would force alert-service, analytics-service, etc. to install
those unrelated dependencies just to check a token's signature. This file
only ever needed `jose`.

IMPORTANT: do NOT add `from __future__ import annotations` to this file.
The nested dependency closures below (require_roles, require_client_scope)
use `Annotated[CurrentUser, Depends(get_current_user)]` where
`get_current_user` is a local variable of the enclosing
make_auth_dependencies() call, not a module-level name. With postponed
evaluation, that annotation becomes a string FastAPI must resolve later
via the function's __globals__ (always the *module's* globals, never an
enclosing function's locals)  -  resolution silently fails, and FastAPI
falls back to treating `current_user` as a required query parameter
instead of an injected dependency (visible as a 422 with
loc=["query","current_user"]). Without postponed evaluation, the
Annotated[...] expression is built eagerly at closure-definition time,
when `get_current_user` is still a real, resolvable object via normal
Python closure scoping.

Usage in any service's router or main.py:

    from app.config import settings
    from services.shared.auth_deps import make_auth_dependencies

    get_current_user, require_roles, require_client_scope, effective_client_filter = \
        make_auth_dependencies(settings)

    PLATFORM_ADMIN = "PLATFORM_ADMIN"
    CLIENT_ADMIN = "CLIENT_ADMIN"
    OPERATOR = "OPERATOR"
    READ_ONLY = "READ_ONLY"
    AUDITOR = "AUDITOR"

    @router.delete("/{client_id}")
    async def delete_client(
        client_id: str,
        current_user: CurrentUser = Depends(require_roles(PLATFORM_ADMIN, CLIENT_ADMIN)),
        ...
    ):
        ...
"""

from dataclasses import dataclass
from typing import Annotated, Any, Dict, Optional, Tuple

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

security = HTTPBearer(auto_error=False)

# Roles that are never client-restricted, regardless of whether a
# client_id happens to be set on their user record.
_UNRESTRICTED_ROLES = frozenset({"PLATFORM_ADMIN"})


def _verify_token(token: str, secret_key: str, algorithm: str = "HS256") -> Dict[str, Any]:
    """Minimal standalone JWT verification  -  same logic as
    services.shared.security.verify_token, duplicated here so this file
    doesn't need to import that module's unrelated pyotp/passlib/
    cryptography dependencies just to check a signature."""
    try:
        return jwt.decode(token, secret_key, algorithms=[algorithm])
    except jwt.ExpiredSignatureError:
        raise ValueError("Token has expired")
    except JWTError:
        raise ValueError("Invalid token")


@dataclass
class CurrentUser:
    id: str
    email: Optional[str]
    role: str
    client_id: Optional[str]

    @property
    def is_unrestricted(self) -> bool:
        """True if this user can see data across all clients.

        Only platform administrators are unrestricted. Every other role,
        including Client Administrator, is tenant-scoped and must carry a
        client_id claim. A missing assignment never means "all clients".
        """
        return self.role in _UNRESTRICTED_ROLES


def make_auth_dependencies(settings) -> Tuple:
    """Build (get_current_user, require_roles, require_client_scope,
    effective_client_filter) bound to one service's settings object.

    `settings` just needs `.secret_key` and `.jwt_algorithm` attributes  - 
    every service's config already has these via SharedSettings.
    """

    async def get_current_user(
            request: Request,
            credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(security)],
    ) -> CurrentUser:
        if credentials is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )
        try:
            payload = _verify_token(
                credentials.credentials, settings.secret_key, settings.jwt_algorithm
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
            ) from exc

        from services.shared.token_denylist import is_revoked

        if await is_revoked(settings, payload.get("jti"), payload.get("sub"), payload.get("iat"),
                            payload.get("client_id")):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has been revoked.",
            )

        user_id = payload.get("sub")
        role = payload.get("role")
        if payload.get("type") != "access" or not user_id or not role:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token payload.",
            )

        perms = payload.get("perms")
        if perms is not None:
            from services.shared.permissions import allowed

            if not allowed(perms, request.method, request.url.path):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Your role does not include this permission.",
                )

        from services.shared import rls

        # Every DB transaction in this request now runs as this tenant.
        rls.set_request_context(payload.get("client_id"), role)
        return CurrentUser(
            id=user_id,
            email=payload.get("email"),
            role=role,
            client_id=payload.get("client_id"),
        )

    def require_roles(*allowed_roles: str):
        """Dependency factory  -  only these roles may proceed.

        Example: Depends(require_roles(PLATFORM_ADMIN, CLIENT_ADMIN))
        """

        async def _check(
                current_user: Annotated[CurrentUser, Depends(get_current_user)],
        ) -> CurrentUser:
            if current_user.role not in allowed_roles:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "This action requires one of the following roles: "
                        f"{', '.join(allowed_roles)}."
                    ),
                )
            return current_user

        return _check

    def require_client_scope(client_id_param: str = "client_id"):
        """Dependency factory for single-resource routes carrying a
        client id in the path or query (e.g. GET /clients/{client_id}).

        Unrestricted users pass straight through. Restricted users are
        rejected if the resource's client_id doesn't match their own.
        """

        async def _check(
                request: Request,
                current_user: Annotated[CurrentUser, Depends(get_current_user)],
        ) -> CurrentUser:
            if current_user.is_unrestricted:
                return current_user
            if not current_user.client_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No client has been assigned to this account.")

            requested = request.path_params.get(
                client_id_param
            ) or request.query_params.get(client_id_param)

            if requested and requested != current_user.client_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have access to this client's data.",
                )
            return current_user

        return _check

    def effective_client_filter(
            current_user: CurrentUser, requested_client_id: Optional[str]
    ) -> Optional[str]:
        """For LIST endpoints with an optional client_id filter.

        Unrestricted users: filter is whatever they asked for (or None =
        all clients). Restricted users: the filter is always forced to
        their own client_id, ignoring whatever was requested  -  this
        silently scopes their results rather than erroring, so a
        restricted user can't probe for the existence of other clients
        via error responses.
        """
        if current_user.is_unrestricted:
            return requested_client_id
        return current_user.client_id or "00000000-0000-0000-0000-000000000000"

    return get_current_user, require_roles, require_client_scope, effective_client_filter