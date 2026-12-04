"""Report builder API: catalog, saved layouts, live preview and generation."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.database import get_db_session
from app.models.report import Report, ReportLayout, ReportStatus, ReportTemplate, ReportTemplateType
from app.routers.reports import _check_client_access, delete_access, get_current_user, write_access
from app.services import builder
from app.tasks.report_tasks import generate_report_task
from services.shared.auth_deps import CurrentUser
from services.shared.utils.audit_client import emit_audit_event

router = APIRouter(prefix="/reports/builder", tags=["Report builder"])


class DateRange(BaseModel):
    start: Optional[str] = Field(default=None, max_length=32)
    end: Optional[str] = Field(default=None, max_length=32)


class LayoutIn(BaseModel):
    client_id: UUID
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=300)
    blocks: List[Dict[str, Any]]


class LayoutPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=300)
    blocks: Optional[List[Dict[str, Any]]] = None


class PreviewIn(BaseModel):
    client_id: UUID
    blocks: List[Dict[str, Any]]
    date_range: DateRange = DateRange()


def _out(l: ReportLayout) -> Dict[str, Any]:
    return {"id": str(l.id), "client_id": str(l.client_id), "name": l.name, "description": l.description,
            "blocks": l.blocks, "created_by": str(l.created_by) if l.created_by else None,
            "created_at": l.created_at.isoformat() if l.created_at else None,
            "updated_at": l.updated_at.isoformat() if l.updated_at else None}


def _blocks(raw) -> List[Dict[str, Any]]:
    try:
        return builder.validate_blocks(raw)
    except builder.BlockError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def _own_client(user: CurrentUser, client_id) -> None:
    if not user.is_unrestricted and str(client_id) != user.client_id:
        raise HTTPException(status_code=403, detail="You can only build reports for your assigned client.")


async def _layout(session: AsyncSession, layout_id: UUID, user: CurrentUser) -> ReportLayout:
    layout = await session.get(ReportLayout, layout_id)
    if layout is None:
        raise HTTPException(status_code=404, detail="Layout not found")
    await _check_client_access(layout, user)
    return layout


@router.get("/catalog", summary="Block types, metrics, data sets and chart series")
async def get_catalog(current_user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    return builder.catalog()


@router.get("/layouts", summary="Saved custom report layouts")
async def list_layouts(client_id: Optional[UUID] = None, session: AsyncSession = Depends(get_db_session),
                       current_user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    stmt = select(ReportLayout).order_by(ReportLayout.updated_at.desc())
    if client_id:
        _own_client(current_user, client_id)
        stmt = stmt.where(ReportLayout.client_id == client_id)
    elif not current_user.is_unrestricted:
        stmt = stmt.where(ReportLayout.client_id == UUID(current_user.client_id))
    return {"items": [_out(l) for l in (await session.execute(stmt)).scalars().all()]}


@router.post("/layouts", status_code=201, summary="Save a new layout")
async def create_layout(body: LayoutIn, request: Request, session: AsyncSession = Depends(get_db_session),
                        current_user: CurrentUser = Depends(write_access)) -> Dict[str, Any]:
    _own_client(current_user, body.client_id)
    layout = ReportLayout(client_id=body.client_id, name=body.name, description=body.description,
                          blocks=_blocks(body.blocks), created_by=UUID(current_user.id))
    session.add(layout)
    await session.commit()
    await session.refresh(layout)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create",
                           resource_type="report_layout", resource_id=str(layout.id), tenant_id=str(body.client_id))
    return _out(layout)


@router.get("/layouts/{layout_id}", summary="One layout")
async def get_layout(layout_id: UUID, session: AsyncSession = Depends(get_db_session),
                     current_user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    return _out(await _layout(session, layout_id, current_user))


@router.put("/layouts/{layout_id}", summary="Update a layout")
async def update_layout(layout_id: UUID, body: LayoutPatch, request: Request,
                        session: AsyncSession = Depends(get_db_session),
                        current_user: CurrentUser = Depends(write_access)) -> Dict[str, Any]:
    layout = await _layout(session, layout_id, current_user)
    if body.name is not None:
        layout.name = body.name
    if body.description is not None:
        layout.description = body.description
    if body.blocks is not None:
        layout.blocks = _blocks(body.blocks)
    layout.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(layout)
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update",
                           resource_type="report_layout", resource_id=str(layout.id), tenant_id=str(layout.client_id))
    return _out(layout)


@router.delete("/layouts/{layout_id}", status_code=204, summary="Delete a layout")
async def delete_layout(layout_id: UUID, request: Request, session: AsyncSession = Depends(get_db_session),
                        current_user: CurrentUser = Depends(delete_access)) -> None:
    layout = await _layout(session, layout_id, current_user)
    await session.delete(layout)
    await session.commit()
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="delete",
                           resource_type="report_layout", resource_id=str(layout_id), tenant_id=str(layout.client_id))


@router.post("/preview", summary="Resolve blocks against live data (no file is produced)")
async def preview(body: PreviewIn, session: AsyncSession = Depends(get_db_session),
                  current_user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    from app.services.report_generator import gather_data

    _own_client(current_user, body.client_id)
    blocks = _blocks(body.blocks)
    data = await gather_data(ReportTemplateType.custom, body.client_id, body.date_range.model_dump(exclude_none=True), session)
    return {"client_name": data.get("client_name"), "blocks": builder.resolve(blocks, data)}


class GenerateIn(BaseModel):
    date_range: DateRange = DateRange()


@router.post("/layouts/{layout_id}/generate", status_code=status.HTTP_202_ACCEPTED,
             summary="Generate a PDF from a saved layout")
async def generate(layout_id: UUID, body: GenerateIn, request: Request,
                   session: AsyncSession = Depends(get_db_session),
                   current_user: CurrentUser = Depends(write_access)) -> Dict[str, Any]:
    layout = await _layout(session, layout_id, current_user)
    template = (await session.execute(select(ReportTemplate).where(
        ReportTemplate.name == ReportTemplateType.custom))).scalar_one_or_none()
    if template is None:
        raise HTTPException(status_code=503, detail="The custom report template is not installed yet.")
    report = Report(client_id=layout.client_id, template_id=template.id, status=ReportStatus.pending,
                    generated_by=UUID(current_user.id),
                    parameters={"layout_id": str(layout.id), "title": layout.name,
                                "description": layout.description, "blocks": layout.blocks,
                                "date_range": body.date_range.model_dump(exclude_none=True)})
    session.add(report)
    await session.commit()
    await session.refresh(report)
    generate_report_task.apply_async(args=[str(report.id)], queue="reports")
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create",
                           resource_type="report", resource_id=str(report.id), tenant_id=str(layout.client_id),
                           details={"layout_id": str(layout.id)})
    return {"report_id": str(report.id), "status": "pending"}
