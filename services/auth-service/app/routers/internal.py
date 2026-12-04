"""Service-to-service endpoints (X-Internal-Token required, not routed by Kong)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import RoleEnum, User
from services.shared.internal_auth import make_internal_auth

router = APIRouter(
    prefix="/internal",
    tags=["Internal"],
    dependencies=[Depends(make_internal_auth(settings))],
)


@router.get("/users/notification-candidates")
async def notification_candidates(
        db: Annotated[AsyncSession, Depends(get_db)],
        client_id: Annotated[str | None, Query()] = None,
) -> dict:
    """Active users who may receive alerts for a client: platform admins,
    plus users assigned to that client."""
    stmt = select(User).where(User.is_active.is_(True))
    if client_id:
        stmt = stmt.where(or_(User.role == RoleEnum.PLATFORM_ADMIN, User.client_id == client_id))
    else:
        stmt = stmt.where(User.role == RoleEnum.PLATFORM_ADMIN)
    users = (await db.execute(stmt)).scalars().all()
    from app.services.consent import state_for_users

    consents = await state_for_users(db, [u.id for u in users])
    return {
        "items": [
            {
                "id": str(u.id),
                "email": u.email,
                "role": u.role.value if u.role else None,
                "client_id": str(u.client_id) if u.client_id else None,
                "is_active": u.is_active,
                "consents": consents.get(str(u.id), {}),
            }
            for u in users
        ]
    }
