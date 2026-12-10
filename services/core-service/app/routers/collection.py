"""Settings API for automatic collection. Uploads are unchanged."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.database import get_db
from app.services import collection_admin as admin
from services.shared.auth_deps import CurrentUser, make_auth_dependencies

router = APIRouter(prefix="/settings/collection", tags=["collection"])
get_current_user, require_roles, _scope, _filter = make_auth_dependencies(app_settings)
admins = require_roles("PLATFORM_ADMIN", "CLIENT_ADMIN")


class ClientUpdate(BaseModel):
    mode: str
    schedule_seconds: int | None = None
    agent_seconds: int | None = None
    stale_after_seconds: int | None = None
    live_enabled: bool | None = None
    live_interval_seconds: int | None = None


class AssetUpdate(BaseModel):
    mode: str | None = None
    live_mode: str | None = None


class RefreshUpdate(BaseModel):
    value: str = Field(..., max_length=8)


def _own(user: CurrentUser, client_id: str | None) -> str | None:
    if user.is_unrestricted:
        return client_id
    if not user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No client has been assigned to this account.")
    if client_id and client_id != user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only manage automatic collection for your own client.")
    return user.client_id


def _origin() -> str:
    origin = (app_settings.public_origin or "https://baseline.example.com").rstrip("/")
    if not origin.startswith("https://"):
        origin = "https://" + origin.split("://", 1)[-1]
    return origin


@router.get("")
async def get_collection(user: CurrentUser = Depends(admins), db: AsyncSession = Depends(get_db)) -> dict:
    return await admin.collection_view(db, client_id=_own(user, None), user_id=user.id, origin=_origin())


@router.get("/refresh")
async def get_refresh(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    scope = None if user.is_unrestricted else user.client_id
    return await admin.refresh_state(db, user.id, scope)


@router.put("/refresh")
async def put_refresh(body: RefreshUpdate, user: CurrentUser = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)) -> dict:
    try:
        await admin.save_refresh(db, user.id, None if user.is_unrestricted else user.client_id, body.value)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return await admin.refresh_state(db, user.id, None if user.is_unrestricted else user.client_id)


@router.put("/clients/{client_id}")
async def put_client(client_id: str, body: ClientUpdate, user: CurrentUser = Depends(admins),
                     db: AsyncSession = Depends(get_db)) -> dict:
    scoped = _own(user, client_id)
    from app.services.client_service import ensure_client_writable

    await ensure_client_writable(db, scoped or client_id)
    try:
        await admin.save_client(db, scoped or client_id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return await admin.collection_view(db, client_id=_own(user, None), user_id=user.id, origin=_origin())


@router.post("/clients/{client_id}/token", status_code=status.HTTP_201_CREATED)
async def post_token(client_id: str, user: CurrentUser = Depends(admins), db: AsyncSession = Depends(get_db)) -> dict:
    scoped = _own(user, client_id)
    from app.services.client_service import ensure_client_writable

    await ensure_client_writable(db, scoped or client_id)
    try:
        raw = await admin.issue_token(db, scoped or client_id, user.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    view = await admin.collection_view(
        db, client_id=_own(user, None), user_id=user.id, origin=_origin(),
        fresh_token=raw, fresh_client=scoped or client_id,
    )
    return {"token": raw, **view}


@router.delete("/clients/{client_id}/token", status_code=status.HTTP_204_NO_CONTENT)
async def delete_token(client_id: str, user: CurrentUser = Depends(admins), db: AsyncSession = Depends(get_db)) -> None:
    await admin.revoke_token(db, _own(user, client_id) or client_id)


@router.get("/assets/{asset_id}")
async def get_asset(asset_id: str, user: CurrentUser = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db)) -> dict:
    row = await admin.asset_collection(db, asset_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    if not user.is_unrestricted and row.get("client_id") != user.client_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    return row


@router.put("/assets/{asset_id}")
async def put_asset(asset_id: str, body: AssetUpdate, user: CurrentUser = Depends(admins),
                    db: AsyncSession = Depends(get_db)) -> dict:
    current = await admin.asset_collection(db, asset_id)
    if current is None or (not user.is_unrestricted and current.get("client_id") != user.client_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    try:
        await admin.save_asset_mode(db, asset_id, body.mode, body.live_mode)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return await admin.asset_collection(db, asset_id)
