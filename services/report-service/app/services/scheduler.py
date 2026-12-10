"""Scheduled report execution engine."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import List

from dateutil.relativedelta import relativedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.report import (
    Report,
    ReportSchedule,
    ReportStatus,
    ScheduleFrequency,
)
from app.schemas.report import ScheduledReportRun

logger = logging.getLogger(__name__)


from services.shared.client_retention import inactive_clients_select


async def check_due_schedules(session: AsyncSession) -> List[ScheduledReportRun]:
    """Return every schedule whose *next_run_at* is <= UTC now and is active."""
    now = datetime.now(timezone.utc)
    result = await session.execute(
        select(ReportSchedule)
        .where(
            ReportSchedule.is_active.is_(True),
            ReportSchedule.next_run_at <= now,
            # Deactivated clients (retention period) are paused.
            ReportSchedule.client_id.not_in(inactive_clients_select()),
        )
        .order_by(ReportSchedule.next_run_at)
    )
    schedules: List[ReportSchedule] = result.scalars().all()

    runs: List[ScheduledReportRun] = []
    for sch in schedules:
        runs.append(
            ScheduledReportRun(
                schedule_id=sch.id,
                client_id=sch.client_id,
                template_id=sch.template_id,
                name=sch.name,
                parameters=sch.parameters,
                recipients=sch.recipients,
            )
        )
    return runs


async def execute_schedule(
    run: ScheduledReportRun,
    session: AsyncSession,
) -> Report:
    """Create a *pending* report from a scheduled run and advance the schedule.

    Returns the newly-created *Report* row.  The caller is responsible for
    committing the transaction and enqueueing the Celery task.
    """
    # 1. Create report record
    report = Report(
        client_id=run.client_id,
        template_id=run.template_id,
        parameters=run.parameters,
        status=ReportStatus.pending,
        schedule_id=run.schedule_id,
    )
    session.add(report)

    # 2. Advance next_run_at on the schedule
    result = await session.execute(
        select(ReportSchedule).where(ReportSchedule.id == run.schedule_id)
    )
    schedule: ReportSchedule = result.scalar_one()

    schedule.last_run_at = datetime.now(timezone.utc)
    schedule.next_run_at = _calculate_next_run(schedule.frequency, schedule.next_run_at)

    # If frequency is "once", deactivate after execution
    if schedule.frequency == ScheduleFrequency.once:
        schedule.is_active = False
        schedule.next_run_at = None

    await session.flush()
    logger.info(
        "Schedule %s executed → report %s, next run at %s",
        run.schedule_id,
        report.id,
        schedule.next_run_at,
    )
    return report


def _calculate_next_run(
    frequency: ScheduleFrequency,
    current: datetime,
) -> datetime:
    """Compute the next run time based on frequency."""
    base = current or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    if frequency == ScheduleFrequency.daily:
        return base + timedelta(days=1)
    if frequency == ScheduleFrequency.weekly:
        return base + timedelta(weeks=1)
    if frequency == ScheduleFrequency.monthly:
        return base + relativedelta(months=1)
    # "once"  -  should not reach here because it is deactivated
    return base
