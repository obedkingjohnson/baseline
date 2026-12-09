"""Saved and shared dashboards."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_metadata_session
from app.services import dashboards as boards
from services.shared.auth_deps import CurrentUser, make_auth_dependencies

router = APIRouter(prefix="/live/dashboards", tags=["dashboards"])
get_current_user, require_roles, _scope, _filter = make_auth_dependencies(settings)
writers = require_roles("PLATFORM_ADMIN", "CLIENT_ADMIN", "OPERATOR")


class DashboardBody(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    client_id: str | None = None
    shared: bool = False
    template_key: str | None = None
    document: dict = Field(default_factory=dict)


def _row(row) -> dict:
    document = row["document"]
    if isinstance(document, str):
        document = json.loads(document)
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "client_id": str(row["client_id"]) if row["client_id"] else None,
        "owner_id": str(row["owner_id"]),
        "shared": row["shared"],
        "template_key": row["template_key"],
        "document": document,
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
    }


def _client(user: CurrentUser, requested: str | None) -> str | None:
    if user.is_unrestricted:
        return requested
    if requested and requested != user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only save dashboards for your own client.")
    return user.client_id


def _visible(user: CurrentUser) -> tuple[str, dict]:
    if user.is_unrestricted:
        return "TRUE", {}
    return "(client_id = CAST(:cid AS uuid) AND (owner_id = CAST(:uid AS uuid) OR shared = true))", {
        "cid": user.client_id, "uid": user.id,
    }


@router.get("/templates")
async def list_templates(user: CurrentUser = Depends(get_current_user)) -> dict:
    del user
    return {"templates": boards.templates()}


@router.get("")
async def list_dashboards(user: CurrentUser = Depends(get_current_user),
                          db: AsyncSession = Depends(get_metadata_session)) -> dict:
    clause, params = _visible(user)
    rows = (await db.execute(text(f"SELECT * FROM live_dashboards WHERE {clause} ORDER BY name"), params)).mappings().all()
    return {"dashboards": [_row(row) for row in rows]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_dashboard(body: DashboardBody, user: CurrentUser = Depends(writers),
                           db: AsyncSession = Depends(get_metadata_session)) -> dict:
    document = body.document
    if body.template_key and not document:
        found = boards.template_by_key(body.template_key)
        if found is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="That template does not exist.")
        document = found["document"]
    try:
        document = boards.validate_document(document)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    dashboard_id = boards.new_id()
    client_id = _client(user, body.client_id)
    await db.execute(text("""
        INSERT INTO live_dashboards (id, name, client_id, owner_id, shared, template_key, document, created_at, updated_at)
        VALUES (CAST(:id AS uuid), :name, CAST(:client AS uuid), CAST(:owner AS uuid), :shared, :template, CAST(:document AS jsonb), now(), now())
    """), {
        "id": dashboard_id, "name": body.name, "client": client_id, "owner": user.id,
        "shared": body.shared, "template": body.template_key, "document": json.dumps(document),
    })
    await db.commit()
    return {"id": dashboard_id}


@router.get("/{dashboard_id}")
async def get_dashboard(dashboard_id: str, user: CurrentUser = Depends(get_current_user),
                        db: AsyncSession = Depends(get_metadata_session)) -> dict:
    row = await _load(db, dashboard_id, user)
    return _row(row)


@router.put("/{dashboard_id}")
async def update_dashboard(dashboard_id: str, body: DashboardBody, user: CurrentUser = Depends(writers),
                           db: AsyncSession = Depends(get_metadata_session)) -> dict:
    current = await _load(db, dashboard_id, user)
    if not user.is_unrestricted and str(current["owner_id"]) != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the owner can change this dashboard.")
    try:
        document = boards.validate_document(body.document)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    await db.execute(text("""
        UPDATE live_dashboards
        SET name = :name, shared = :shared, document = CAST(:document AS jsonb), updated_at = now()
        WHERE id = CAST(:id AS uuid)
    """), {"id": dashboard_id, "name": body.name, "shared": body.shared, "document": json.dumps(document)})
    await db.commit()
    return {"id": dashboard_id}


@router.delete("/{dashboard_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_dashboard(dashboard_id: str, user: CurrentUser = Depends(writers),
                           db: AsyncSession = Depends(get_metadata_session)) -> None:
    current = await _load(db, dashboard_id, user)
    if not user.is_unrestricted and str(current["owner_id"]) != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the owner can delete this dashboard.")
    await db.execute(text("DELETE FROM live_dashboards WHERE id = CAST(:id AS uuid)"), {"id": dashboard_id})
    await db.commit()


@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_dashboard(body: DashboardBody, user: CurrentUser = Depends(writers),
                           db: AsyncSession = Depends(get_metadata_session)) -> dict:
    return await create_dashboard(body, user, db)


async def _load(db: AsyncSession, dashboard_id: str, user: CurrentUser):
    clause, params = _visible(user)
    params["id"] = dashboard_id
    row = (await db.execute(text(
        f"SELECT * FROM live_dashboards WHERE id = CAST(:id AS uuid) AND {clause}"
    ), params)).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard not found.")
    return row
