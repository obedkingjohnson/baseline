"""Report-service REST API router."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status, Request
from sqlalchemy import select, desc, func, text as select_text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings as app_settings
from app.database import get_db_session
from app.models.report import (
    Report,
    ReportSchedule,
    ReportStatus,
    ReportTemplate,
)
from app.schemas.report import (
    GenerateReportRequest,
    ReportResponse,
    ReportScheduleCreate,
    ReportScheduleResponse,
    ReportScheduleUpdate,
    ReportTemplateResponse,
    TableExportRequest,
)
from app.services.scheduler import execute_schedule
from app.tasks.report_tasks import generate_report_task
from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from services.shared.utils.audit_client import emit_audit_event

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/reports", tags=["Reports"])

get_current_user, require_roles, require_client_scope, effective_client_filter = (
    make_auth_dependencies(app_settings)
)

PLATFORM_ADMIN = "PLATFORM_ADMIN"
CLIENT_ADMIN = "CLIENT_ADMIN"
OPERATOR = "OPERATOR"

# Viewer/Auditor may only view/download reports, never generate, schedule,
# or edit anything. Operator has full reports access per spec ("Operator
# can have access to reports and alerts"). Delete stays admin-only
# everywhere, per "only client admin and system admin should be able to
# delete something".
write_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN, OPERATOR)
delete_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN)


async def _check_client_access(resource, current_user: CurrentUser):
    """Reports/schedules carry client_id directly but not in the URL, so
    per-item endpoints fetch the row first and check ownership here."""
    if current_user.is_unrestricted:
        return
    if str(resource.client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this client's reports.",
        )


# ============================================================================
# Templates
# ============================================================================

@router.get(
    "/templates",
    response_model=List[ReportTemplateResponse],
    summary="List available report templates",
)
async def list_templates(
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> List[ReportTemplate]:
    """Return all report templates with descriptions and parameter schemas.

    Template metadata isn't client-specific or sensitive, so this stays
    open to any authenticated role at the API level  -  the Reports page
    hides this section from Viewer in the UI, but there's nothing here
    worth blocking server-side.
    """
    result = await session.execute(select(ReportTemplate).order_by(ReportTemplate.name))
    return list(result.scalars().all())


# ============================================================================
# Report generation
# ============================================================================

@router.post(
    "/generate",
    response_model=Dict[str, Any],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger a new report generation job",
)
async def trigger_report_generation(
        req: GenerateReportRequest,
        request: Request,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(write_access),
) -> Dict[str, Any]:
    """Validate, persist a pending report record, and enqueue Celery task."""
    if not current_user.is_unrestricted and str(req.client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only generate reports for your assigned client.",
        )

    # Validate template exists
    tmpl_result = await session.execute(
        select(ReportTemplate).where(ReportTemplate.id == req.template_id)
    )
    template: Optional[ReportTemplate] = tmpl_result.scalar_one_or_none()
    if template is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template {req.template_id} not found",
        )

    # Create pending report record
    report = Report(
        client_id=req.client_id,
        template_id=req.template_id,
        parameters=req.parameters,
        status=ReportStatus.pending,
        generated_by=UUID(current_user.id),
    )
    session.add(report)
    await session.commit()
    await session.refresh(report)

    # Enqueue async generation
    generate_report_task.apply_async(args=[str(report.id)], queue="reports")
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create", resource_type="report", resource_id=str(report.id), tenant_id=str(req.client_id), details={"client_id": str(req.client_id), "template": str(template.name.value)})

    return {"report_id": str(report.id), "status": "pending"}


# ============================================================================
# Report listing & download
# ============================================================================

@router.get(
    "/",
    response_model=Dict[str, Any],
    summary="List generated reports (paginated)",
)
async def list_reports(
        client_id: Optional[UUID] = Query(None),
        template_id: Optional[UUID] = Query(None),
        status: Optional[ReportStatus] = Query(None),
        generated_by: Optional[UUID] = Query(None),
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100),
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Return paginated reports with optional filters."""
    scoped_client_id = effective_client_filter(
        current_user, str(client_id) if client_id else None
    )

    stmt = select(Report).options(
        selectinload(Report.template),  # type: ignore[arg-type]
    )

    if scoped_client_id:
        stmt = stmt.where(Report.client_id == UUID(scoped_client_id))
    if template_id:
        stmt = stmt.where(Report.template_id == template_id)
    if status:
        stmt = stmt.where(Report.status == status)
    if generated_by:
        stmt = stmt.where(Report.generated_by == generated_by)

    # Count  -  build a count query over the *same filtered* statement rather
    # than calling the non-existent Subquery.count(). func.count() over
    # select_from(stmt.subquery()) correctly applies all filters above.
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_result = await session.execute(count_stmt)
    total = total_result.scalar() or 0

    # Page
    stmt = stmt.order_by(desc(Report.created_at)).offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(stmt)
    rows: List[Report] = list(result.scalars().all())

    # Hydrate template_name
    items: List[Dict[str, Any]] = []
    for r in rows:
        d = ReportResponse.model_validate(r).model_dump()
        d["template_name"] = r.template.name if r.template else None
        items.append(d)

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


@router.get(
    "/{report_id}/download",
    summary="Stream a completed report's PDF",
)
async def download_report(
        report_id: UUID,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(get_current_user),
):
    """Stream the PDF bytes directly from MinIO through this service.

    Presigned MinIO URLs don't work here because nginx and MinIO sit on
    separate Docker networks (baseline-public vs. the internal-only
    baseline-internal)  -  nginx can never reach minio:9000 directly,
    regardless of proxy config. report-service *can* reach MinIO (same
    network as the upload path), so it fetches the object itself and
    streams it back through the same Kong route every other request
    already uses successfully.
    """
    from fastapi.responses import StreamingResponse

    result = await session.execute(
        select(Report).options(selectinload(Report.template)).where(Report.id == report_id)
    )
    report: Optional[Report] = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    await _check_client_access(report, current_user)
    if report.status != ReportStatus.completed or not report.minio_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Report not ready (status={report.status.value})",
        )

    try:
        from minio import Minio  # type: ignore[import-untyped]

        minio_client = Minio(
            app_settings.minio_endpoint,
            access_key=app_settings.minio_access_key,
            secret_key=app_settings.minio_secret_key,
            secure=False,
        )
        bucket, object_name = report.minio_path.split("/", 1)
        response = minio_client.get_object(bucket, object_name)

        def _stream():
            try:
                for chunk in response.stream(32 * 1024):
                    yield chunk
            finally:
                response.close()
                response.release_conn()

        client_name = "client"
        try:
            client_name = (await session.execute(select_text("SELECT name FROM clients WHERE id=:id"), {"id": report.client_id})).scalar_one_or_none() or "client"
        except Exception:
            pass
        safe_client = "-".join(str(client_name).strip().split())
        report_type = report.template.name.value if report.template else "report"
        stamp = (report.completed_at or report.generated_at or report.created_at).strftime("%Y-%m-%d") if (report.completed_at or report.generated_at or report.created_at) else "report"
        filename = f"Baseline-Pro_{safe_client}_{report_type}_{stamp}.pdf"
        return StreamingResponse(
            _stream(),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to stream report file: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load report file",
        ) from exc


@router.get(
    "/{report_id}/export",
    summary="Export a report's data as CSV, Excel or JSON",
)
async def export_report(
        report_id: UUID,
        format: str = Query("xlsx", pattern="^(csv|xlsx|json)$"),
        section: str = Query("assets", pattern="^(assets|alerts|findings|categories)$"),
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(get_current_user),
):
    """Same data set as the PDF, read live under the caller's RLS context.

    CSV holds one section (assets, alerts, findings or categories); Excel
    holds every section as its own sheet; JSON holds everything.
    """
    from fastapi.responses import Response

    from app.services.exporter import build_export
    from app.services.report_generator import gather_data

    result = await session.execute(
        select(Report).options(selectinload(Report.template)).where(Report.id == report_id)
    )
    report: Optional[Report] = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    await _check_client_access(report, current_user)
    params = report.parameters or {}
    data = await gather_data(report.template.name, report.client_id,
                             params.get("date_range", {}), session, asset_ids=params.get("asset_ids"))
    content, media_type, ext = build_export(data, format, section)
    report_type = report.template.name.value if report.template else "report"
    suffix = f"_{section}" if format == "csv" else ""
    filename = f"Baseline-Pro_{report_type}_{str(report.id)[:8]}{suffix}.{ext}"
    return Response(content=content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get(
    "/performance/{asset_id}/pdf",
    summary="PDF of an asset's Performance tab for the selected metric categories",
)
async def performance_pdf(
        asset_id: UUID,
        categories: str = Query(..., min_length=1, max_length=1000,
                                description="Comma-separated category keys, e.g. cpu_processor,memory"),
        upload_id: Optional[UUID] = Query(None, description="Analysed upload to use; defaults to the latest"),
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(get_current_user),
):
    """Read-only export: every role that can open the asset may download it,
    including Read-Only Viewer and Auditor (BRD: "Export data in standard
    formats"). Rendered on the fly with the branded report template; nothing
    is stored."""
    from fastapi.responses import Response

    from app.services.report_generator import (
        CATEGORY_LABELS, _client_branding, gather_performance, html_to_pdf, render_performance_html,
    )

    selected = [c.strip() for c in categories.split(",") if c.strip()]
    if not selected or any(c not in CATEGORY_LABELS for c in selected):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown or empty metric category selection")
    asset = (await session.execute(select_text(
        "SELECT a.id, a.tenant_id, a.hostname, a.machine_id, a.os_version, c.name AS client_name "
        "FROM assets a LEFT JOIN clients c ON c.id=a.tenant_id WHERE a.id=:id"), {"id": asset_id})).mappings().one_or_none()
    if asset is None or (not current_user.is_unrestricted and str(asset["tenant_id"]) != current_user.client_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")
    asset_row = dict(asset)
    asset_row["branding"] = await _client_branding(asset_row.get("tenant_id"), session)
    data = await gather_performance(asset_row, selected, upload_id, session)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No completed analysis for this asset")
    requester = None
    try:
        async with session.begin_nested():
            requester = (await session.execute(select_text(
                "SELECT COALESCE(NULLIF(TRIM(full_name), ''), email) FROM users WHERE id=:id"),
                {"id": current_user.id})).scalar_one_or_none()
    except Exception:
        requester = None
    requester = requester or current_user.email or "Baseline"
    pdf = html_to_pdf(render_performance_html(data, requester))
    safe_host = "-".join(str(asset["hostname"]).strip().split()) or "asset"
    safe_host = "".join(ch for ch in safe_host if ch.isalnum() or ch in "-_.") or "asset"
    filename = f"Baseline-Pro_{safe_host}_performance_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post(
    "/export/pdf",
    summary="PDF of a page export (Health Analytics, Alerts or Audit Logs)",
)
async def table_export_pdf(
        body: TableExportRequest,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(get_current_user),
):
    """Read-only export for every role, including Read-Only Viewer and
    Auditor (BRD: "Export data in standard formats"). The page sends the rows
    it already loaded through its own tenant-scoped APIs, the same rows its
    CSV export contains, so the PDF matches the CSV and the page's filters.
    Rendered on the fly with the branded report template; nothing is stored.
    The header shows the caller's own client for tenant users; only platform
    admins may label the scope themselves."""
    from fastapi.responses import Response

    from app.services.report_generator import html_to_pdf, render_table_html

    scope = (body.scope or "").strip() or "All clients"
    if not current_user.is_unrestricted:
        scope = "-"
        try:
            async with session.begin_nested():
                scope = (await session.execute(select_text("SELECT name FROM clients WHERE id=:id"),
                                               {"id": current_user.client_id})).scalar_one_or_none() or "-"
        except Exception:
            scope = "-"
    requester = None
    try:
        async with session.begin_nested():
            requester = (await session.execute(select_text(
                "SELECT COALESCE(NULLIF(TRIM(full_name), ''), email) FROM users WHERE id=:id"),
                {"id": current_user.id})).scalar_one_or_none()
    except Exception:
        requester = None
    requester = requester or current_user.email or "Baseline"
    pdf = html_to_pdf(render_table_html(
        body.kind, body.columns, body.rows, [s.model_dump() for s in body.summary], scope,
        (body.filters or "").strip(), requester))
    names = {"analytics": "health-analytics", "alerts": "alerts", "audit": "audit-logs"}
    filename = f"Baseline-Pro_{names[body.kind]}_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post(
    "/{report_id}/resend",
    response_model=Dict[str, Any],
    summary="Re-send a scheduled report to its recipients",
)
async def resend_report(
        report_id: UUID,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(write_access),
) -> Dict[str, Any]:
    from minio import Minio  # type: ignore[import-untyped]

    from app.services.delivery import deliver_report
    from app.services.report_generator import gather_data

    result = await session.execute(
        select(Report).options(selectinload(Report.template)).where(Report.id == report_id))
    report: Optional[Report] = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    await _check_client_access(report, current_user)
    if not report.schedule_id or report.status != ReportStatus.completed or not report.minio_path:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Only completed scheduled reports can be re-sent")
    client = Minio(app_settings.minio_endpoint, access_key=app_settings.minio_access_key,
                   secret_key=app_settings.minio_secret_key, secure=False)
    bucket, object_name = report.minio_path.split("/", 1)
    obj = client.get_object(bucket, object_name)
    try:
        pdf = obj.read()
    finally:
        obj.close()
        obj.release_conn()
    params = report.parameters or {}
    data = await gather_data(report.template.name, report.client_id,
                             params.get("date_range", {}), session, asset_ids=params.get("asset_ids"))
    outcome = await deliver_report(report, pdf, data, session)
    await session.commit()
    return {"report_id": str(report.id), "delivery_status": outcome}


@router.delete(
    "/{report_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a generated report",
)
async def delete_report(
        report_id: UUID,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(delete_access),
) -> None:
    """Delete a report record and, best-effort, its PDF in MinIO. Admin-only."""
    result = await session.execute(select(Report).where(Report.id == report_id))
    report: Optional[Report] = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    await _check_client_access(report, current_user)

    if report.status == ReportStatus.completed and report.minio_path:
        try:
            from minio import Minio  # type: ignore[import-untyped]

            minio_client = Minio(
                app_settings.minio_endpoint,
                access_key=app_settings.minio_access_key,
                secret_key=app_settings.minio_secret_key,
                secure=False,
            )
            bucket, object_name = report.minio_path.split("/", 1)
            minio_client.remove_object(bucket, object_name)
        except Exception as exc:
            # Don't fail the whole delete if MinIO cleanup fails  -  the
            # report record is the source of truth for the UI; an
            # orphaned object left in the bucket is a minor cleanup
            # concern, not a reason to block the user's delete action.
            logger.warning("Failed to remove MinIO object for report %s: %s", report_id, exc)

    await session.delete(report)
    await session.commit()


# ============================================================================
# Schedules
# ============================================================================

@router.get(
    "/schedules",
    response_model=List[ReportScheduleResponse],
    summary="List report schedules",
)
async def list_schedules(
        client_id: Optional[UUID] = Query(None),
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> List[ReportSchedule]:
    """Return all report schedules, optionally filtered by client."""
    scoped_client_id = effective_client_filter(
        current_user, str(client_id) if client_id else None
    )

    stmt = select(ReportSchedule).options(
        selectinload(ReportSchedule.template),  # type: ignore[arg-type]
    ).order_by(ReportSchedule.created_at)
    if scoped_client_id:
        stmt = stmt.where(ReportSchedule.client_id == UUID(scoped_client_id))
    result = await session.execute(stmt)
    rows = list(result.scalars().all())
    # Hydrate template_name
    for row in rows:
        row.template_name = row.template.name if row.template else None  # type: ignore[attr-defined]
    return rows


@router.post(
    "/schedules",
    response_model=ReportScheduleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new report schedule",
)
async def create_schedule(
        req: ReportScheduleCreate,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(write_access),
) -> ReportSchedule:
    """Persist a new schedule."""
    if not current_user.is_unrestricted and str(req.client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only schedule reports for your assigned client.",
        )

    # Validate template
    tmpl_result = await session.execute(
        select(ReportTemplate).where(ReportTemplate.id == req.template_id)
    )
    if tmpl_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template {req.template_id} not found",
        )

    schedule = ReportSchedule(
        client_id=req.client_id,
        template_id=req.template_id,
        name=req.name,
        parameters=req.parameters,
        frequency=req.frequency,
        recipients=req.recipients,
        next_run_at=req.next_run_at,
        is_active=req.is_active,
    )
    session.add(schedule)
    await session.commit()
    result = await session.execute(
        select(ReportSchedule)
        .options(selectinload(ReportSchedule.template))
        .where(ReportSchedule.id == schedule.id)
    )
    schedule = result.scalar_one()
    schedule.template_name = schedule.template.name if schedule.template else None  # type: ignore[attr-defined]
    return schedule


@router.put(
    "/schedules/{schedule_id}",
    response_model=ReportScheduleResponse,
    summary="Update a report schedule",
)
async def update_schedule(
        schedule_id: UUID,
        req: ReportScheduleUpdate,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(write_access),
) -> ReportSchedule:
    """Partial update of an existing schedule."""
    result = await session.execute(
        select(ReportSchedule)
        .options(selectinload(ReportSchedule.template))  # type: ignore[arg-type]
        .where(ReportSchedule.id == schedule_id)
    )
    schedule: Optional[ReportSchedule] = result.scalar_one_or_none()
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    await _check_client_access(schedule, current_user)

    if req.name is not None:
        schedule.name = req.name
    if req.parameters is not None:
        schedule.parameters = req.parameters
    if req.frequency is not None:
        schedule.frequency = req.frequency
    if req.recipients is not None:
        schedule.recipients = req.recipients
    if req.next_run_at is not None:
        schedule.next_run_at = req.next_run_at
    if req.is_active is not None:
        schedule.is_active = req.is_active
    if req.template_id is not None:
        tmpl_result = await session.execute(
            select(ReportTemplate).where(ReportTemplate.id == req.template_id)
        )
        if tmpl_result.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Template {req.template_id} not found",
            )
        schedule.template_id = req.template_id

    await session.commit()
    result = await session.execute(
        select(ReportSchedule)
        .options(selectinload(ReportSchedule.template))
        .where(ReportSchedule.id == schedule.id)
    )
    schedule = result.scalar_one()
    schedule.template_name = schedule.template.name if schedule.template else None  # type: ignore[attr-defined]
    return schedule


@router.delete(
    "/schedules/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a report schedule",
)
async def delete_schedule(
        schedule_id: UUID,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(delete_access),
) -> None:
    """Remove a schedule permanently. Admin-only."""
    result = await session.execute(
        select(ReportSchedule).where(ReportSchedule.id == schedule_id)
    )
    schedule: Optional[ReportSchedule] = result.scalar_one_or_none()
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    await _check_client_access(schedule, current_user)
    await session.delete(schedule)
    await session.commit()


@router.post(
    "/schedules/{schedule_id}/trigger",
    response_model=Dict[str, Any],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Manually trigger a scheduled report",
)
async def trigger_schedule(
        request: Request,
        schedule_id: UUID,
        session: AsyncSession = Depends(get_db_session),
        current_user: CurrentUser = Depends(write_access),
) -> Dict[str, Any]:
    """Execute a schedule immediately, creating a report and enqueuing generation."""
    from app.schemas.report import ScheduledReportRun

    result = await session.execute(
        select(ReportSchedule)
        .options(selectinload(ReportSchedule.template))  # type: ignore[arg-type]
        .where(ReportSchedule.id == schedule_id)
    )
    schedule: Optional[ReportSchedule] = result.scalar_one_or_none()
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    await _check_client_access(schedule, current_user)

    run = ScheduledReportRun(
        schedule_id=schedule.id,
        client_id=schedule.client_id,
        template_id=schedule.template_id,
        name=schedule.name,
        parameters=schedule.parameters,
        recipients=schedule.recipients,
    )

    report = await execute_schedule(run, session)
    await session.commit()

    generate_report_task.apply_async(args=[str(report.id)], queue="reports")
    await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="create", resource_type="report", resource_id=str(report.id), tenant_id=str(schedule.client_id), details={"client_id": str(schedule.client_id), "template": str(schedule.template.name.value) if schedule.template else None, "schedule_id": str(schedule.id)})
    return {"report_id": str(report.id), "schedule_id": str(schedule.id), "status": "queued"}

    return {"report_id": str(report.id), "status": "pending"}