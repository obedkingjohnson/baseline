"""User management router with RBAC and tenant scoping."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import (
    get_current_user,
    require_client_admin_or_above,
)
from app.models.audit import AuditAction
from app.models.user import RoleEnum, User
from app.services.audit_service import write_audit_event
from app.schemas.user import (
    UserCreate,
    UserListResponse,
    UserResponse,
    UserUpdate,
)
from services.shared.security import hash_password
from services.shared.utils.exceptions import AuthorizationError, NotFoundError, ValidationError

router = APIRouter(prefix="/users", tags=["Users"])


async def _end_sessions(user_id: str) -> None:
    """Reject every token already issued to this user, on every service."""
    from app.dependencies import get_redis
    from services.shared.token_denylist import revoke_user_sessions

    await revoke_user_sessions(await get_redis(), user_id)


# ---------------------------------------------------------------------------
# GET /users/
# ---------------------------------------------------------------------------

@router.get(
    "/",
    response_model=UserListResponse,
    status_code=status.HTTP_200_OK,
    summary="List users",
    description="List users paginated. Tenant-filtered unless caller is platform_admin.",
)
async def list_users(
        request: Request,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=500)] = 20,
) -> UserListResponse:
    # Build base query
    stmt = select(User)

    # Tenant filtering: non-platform-admins only see their own tenant's users
    if current_user.role != RoleEnum.PLATFORM_ADMIN:
        if current_user.client_id is None:
            # A tenant-less non-admin must not see every tenant's users.
            stmt = stmt.where(False)
        else:
            stmt = stmt.where(User.client_id == current_user.client_id)

    # Count total
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_result = await db.execute(count_stmt)
    total = total_result.scalar_one()

    # Paginate
    stmt = stmt.order_by(User.created_at.desc())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(stmt)
    users = result.scalars().all()

    pages = (total + page_size - 1) // page_size if total > 0 else 1

    return UserListResponse(
        items=[UserResponse.model_validate(u) for u in users],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


# ---------------------------------------------------------------------------
# POST /users/
# ---------------------------------------------------------------------------

@router.post(
    "/",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create user",
    description="Create a new user. Client admins can only create users in their own tenant.",
)
async def create_user(
        request: Request,
        body: UserCreate,
        current_user: Annotated[User, Depends(require_client_admin_or_above)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    # Tenant scoping: client_admin can only create within their client
    if current_user.role == RoleEnum.CLIENT_ADMIN:
        if body.client_id and body.client_id != current_user.client_id:
            raise AuthorizationError("Cannot create user for a different tenant.")
        # Force client_id to current user's client
        body.client_id = current_user.client_id

        # Client admin cannot create platform_admin
        if body.role == RoleEnum.PLATFORM_ADMIN:
            raise AuthorizationError("Cannot create platform admin users.")

    from app.services import policy

    policy.check_password(body.password)

    # Check email uniqueness
    email = body.email.strip().lower()
    existing = await db.execute(select(User).where(func.lower(User.email) == email))
    if existing.scalar_one_or_none():
        raise ValidationError("Email already registered.")

    user = User(
        email=email,
        hashed_password=hash_password(body.password),
        full_name=body.full_name,
        phone=body.phone,
        job_title=body.job_title,
        role=body.role,
        client_id=body.client_id,
        is_active=True,
        mfa_enabled=False,
        must_change_password=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    await write_audit_event(
        db, action=AuditAction.CREATE, actor=current_user, request=request,
        resource_type="user", resource_id=str(user.id),
        details={"target_email": user.email, "role": user.role.value if user.role else None},
    )

    return UserResponse.model_validate(user)


# ---------------------------------------------------------------------------
# GET /users/roles  -  must be before /{user_id} to avoid route conflict
# ---------------------------------------------------------------------------

@router.get(
    "/roles",
    status_code=status.HTTP_200_OK,
    summary="List all roles",
    description="Return all available RBAC roles with descriptions.",
)
async def list_roles() -> dict:
    roles = {
        RoleEnum.PLATFORM_ADMIN.value: {
            "description": "Full system access across all tenants",
            "level": 5,
        },
        RoleEnum.CLIENT_ADMIN.value: {
            "description": "Full access within their assigned tenant",
            "level": 4,
        },
        RoleEnum.OPERATOR.value: {
            "description": "Can perform operational tasks within their tenant",
            "level": 3,
        },
        RoleEnum.READ_ONLY.value: {
            "description": "Read-only access to resources in their tenant",
            "level": 2,
        },
        RoleEnum.AUDITOR.value: {
            "description": "Can view and export audit logs within their tenant",
            "level": 2,
        },
    }
    return {"roles": roles}


# ---------------------------------------------------------------------------
# GET /users/{id}
# ---------------------------------------------------------------------------

@router.get(
    "/{user_id}",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get user",
    description="Get a single user by UUID.",
)
async def get_user(
        user_id: UUID,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")

    # Tenant check
    if current_user.role != RoleEnum.PLATFORM_ADMIN:
        if current_user.client_id is None or user.client_id != current_user.client_id:
            raise AuthorizationError("Access denied for this tenant.")

    return UserResponse.model_validate(user)


# ---------------------------------------------------------------------------
# PUT /users/{id}  -  admin user update (role, active, tenant)
# ---------------------------------------------------------------------------

@router.put(
    "/{user_id}",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Update user",
    description="Update user fields. Cannot modify platform admins unless you are one.",
)
async def update_user(
        request: Request,
        user_id: UUID,
        body: UserUpdate,
        current_user: Annotated[User, Depends(require_client_admin_or_above)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")

    # Tenant check
    if current_user.role != RoleEnum.PLATFORM_ADMIN:
        if current_user.client_id is None or user.client_id != current_user.client_id:
            raise AuthorizationError("Access denied for this tenant.")
        # Client admin cannot promote to platform_admin
        if body.role and body.role == RoleEnum.PLATFORM_ADMIN:
            raise AuthorizationError("Cannot assign platform admin role.")

    # Cannot modify other platform admins unless you are one
    if user.role == RoleEnum.PLATFORM_ADMIN and current_user.role != RoleEnum.PLATFORM_ADMIN:
        raise AuthorizationError("Cannot modify platform admin users.")

    changed_fields = [
        name for name in ("full_name", "phone", "job_title", "role", "client_id", "is_active")
        if getattr(body, name) is not None
    ]

    # Apply updates
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.phone is not None:
        user.phone = body.phone
    if body.job_title is not None:
        user.job_title = body.job_title
    if body.role is not None:
        user.role = body.role
    if (
        body.client_id is not None
        and current_user.role != RoleEnum.PLATFORM_ADMIN
        and body.client_id != current_user.client_id
    ):
        raise AuthorizationError("Cannot move a user to a different tenant.")
    if body.client_id is not None:
        user.client_id = body.client_id
    deactivated = body.is_active is False and user.is_active
    if body.is_active is not None:
        user.is_active = body.is_active

    await db.commit()
    await db.refresh(user)
    if deactivated:
        # End every session now: other services trust the access token until
        # it expires, so the per-user revocation cutoff is what stops it.
        await _end_sessions(str(user.id))
    await write_audit_event(
        db, action=AuditAction.UPDATE, actor=current_user, request=request,
        resource_type="user", resource_id=str(user.id),
        details={"target_email": user.email, "changed_fields": changed_fields},
    )

    return UserResponse.model_validate(user)


# ---------------------------------------------------------------------------
# PATCH /users/{id}/profile  -  self-service profile update
# ---------------------------------------------------------------------------

@router.patch(
    "/{user_id}/profile",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Update own profile",
    description="Allows a user to update their own full_name, phone, and job_title only.",
)
async def update_own_profile(
        request: Request,
        user_id: UUID,
        body: UserUpdate,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    if str(current_user.id) != str(user_id):
        raise AuthorizationError("You can only update your own profile.")
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.phone is not None:
        user.phone = body.phone
    if body.job_title is not None:
        user.job_title = body.job_title
    await db.commit()
    await db.refresh(user)
    await write_audit_event(
        db, action=AuditAction.UPDATE, actor=current_user, request=request,
        resource_type="profile", resource_id=str(user.id),
        details={"status": "success"},
    )
    return UserResponse.model_validate(user)


# ---------------------------------------------------------------------------
# DELETE /users/{id}  -  soft delete
# ---------------------------------------------------------------------------

@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft delete user",
    description="Deactivate a user (soft delete). Cannot delete platform admins unless you are one.",
)
async def delete_user(
        request: Request,
        user_id: UUID,
        current_user: Annotated[User, Depends(require_client_admin_or_above)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")

    # Tenant check
    if current_user.role != RoleEnum.PLATFORM_ADMIN:
        if current_user.client_id is None or user.client_id != current_user.client_id:
            raise AuthorizationError("Access denied for this tenant.")

    # Cannot delete platform admins
    if user.role == RoleEnum.PLATFORM_ADMIN and current_user.role != RoleEnum.PLATFORM_ADMIN:
        raise AuthorizationError("Cannot delete platform admin users.")

    target_email = user.email
    target_id = str(user.id)
    await db.delete(user)
    await db.commit()
    await _end_sessions(target_id)
    await write_audit_event(
        db, action=AuditAction.DELETE, actor=current_user, request=request,
        resource_type="user", resource_id=target_id,
        details={"target_email": target_email},
    )


# ---------------------------------------------------------------------------
# POST /users/{id}/reset-password
# ---------------------------------------------------------------------------

@router.post(
    "/{user_id}/reset-password",
    status_code=status.HTTP_200_OK,
    summary="Reset user password",
    description="Generate and set a temporary password for a user.",
)
async def reset_password(
        request: Request,
        user_id: UUID,
        current_user: Annotated[User, Depends(require_client_admin_or_above)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Reset a user's password to a temporary value. Returns the temp password."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")

    # Tenant check
    if current_user.role != RoleEnum.PLATFORM_ADMIN:
        if current_user.client_id is None or user.client_id != current_user.client_id:
            raise AuthorizationError("Access denied for this tenant.")

    if user.id == current_user.id:
        raise ValidationError("Use Settings > Profile to change your own password.")
    from app.dependencies import get_redis
    from app.services import policy
    from datetime import datetime, timezone
    from services.shared.token_denylist import revoke_user_sessions

    temp_password = policy.generate_temporary_password()
    user.hashed_password = hash_password(temp_password)
    # The temporary password only opens the set-password step: the user must
    # choose their own before any session is issued, and every existing
    # session (all devices) is signed out now.
    user.must_change_password = True
    user.password_changed_at = datetime.now(timezone.utc)
    await db.commit()
    await revoke_user_sessions(await get_redis(), str(user.id))
    await write_audit_event(
        db, action=AuditAction.UPDATE, actor=current_user, request=request,
        resource_type="password_reset", resource_id=str(user.id),
        details={"target_email": user.email, "status": "success"},
    )

    return {"temporary_password": temp_password, "message": "Password reset successful. User must change on next login."}


# ---------------------------------------------------------------------------
# POST /users/{id}/reset-mfa
# ---------------------------------------------------------------------------

@router.post(
    "/{user_id}/reset-mfa",
    status_code=status.HTTP_200_OK,
    summary="Reset a user's MFA",
    description="Clear the user's authenticator (for a lost phone). They must enrol a new one at their next sign-in. All their sessions are signed out.",
)
async def reset_mfa(
        request: Request,
        user_id: UUID,
        current_user: Annotated[User, Depends(require_client_admin_or_above)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")
    if current_user.role != RoleEnum.PLATFORM_ADMIN:
        if current_user.client_id is None or user.client_id != current_user.client_id:
            raise AuthorizationError("Access denied for this tenant.")
    if user.id == current_user.id:
        raise ValidationError("Ask another administrator to reset your own MFA.")
    from app.dependencies import get_redis
    from services.shared.token_denylist import revoke_user_sessions

    user.mfa_enabled = False
    user.mfa_secret_encrypted = None
    await db.commit()
    await revoke_user_sessions(await get_redis(), str(user.id))
    await write_audit_event(
        db, action=AuditAction.UPDATE, actor=current_user, request=request,
        resource_type="mfa_reset", resource_id=str(user.id),
        details={"target_email": user.email, "status": "success"},
    )
    return {"message": "MFA reset. The user must set up a new authenticator at their next sign-in."}


# ---------------------------------------------------------------------------
# GET /users/{id}/permissions
# ---------------------------------------------------------------------------

@router.get(
    "/{user_id}/permissions",
    status_code=status.HTTP_200_OK,
    summary="Get user permissions",
    description="Return the permission matrix for a user based on their role.",
)
async def get_user_permissions(
        user_id: UUID,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")

    # Tenant check
    if current_user.role != RoleEnum.PLATFORM_ADMIN:
        if current_user.client_id is None or user.client_id != current_user.client_id:
            raise AuthorizationError("Access denied for this tenant.")

    # Permission matrix per role
    permission_matrix = {
        RoleEnum.PLATFORM_ADMIN: {
            "users": ["create", "read", "update", "delete", "list"],
            "clients": ["create", "read", "update", "delete", "list"],
            "settings": ["read", "update"],
            "audit": ["read", "export"],
            "all_tenants": True,
        },
        RoleEnum.CLIENT_ADMIN: {
            "users": ["create", "read", "update", "delete", "list"],
            "clients": ["read"],
            "settings": ["read", "update"],
            "audit": ["read", "export"],
            "all_tenants": False,
        },
        RoleEnum.OPERATOR: {
            "users": ["read", "list"],
            "clients": ["read"],
            "settings": ["read"],
            "audit": ["read"],
            "all_tenants": False,
        },
        RoleEnum.READ_ONLY: {
            "users": ["read", "list"],
            "clients": ["read"],
            "settings": ["read"],
            "audit": ["read"],
            "all_tenants": False,
        },
        RoleEnum.AUDITOR: {
            "users": ["read", "list"],
            "clients": ["read"],
            "settings": ["read"],
            "audit": ["read", "export"],
            "all_tenants": False,
        },
    }

    return {
        "user_id": str(user.id),
        "role": user.role.value,
        "permissions": permission_matrix.get(user.role, {}),
    }