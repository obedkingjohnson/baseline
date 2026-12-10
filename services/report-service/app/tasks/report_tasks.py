"""Celery tasks for report generation and scheduled execution."""
from __future__ import annotations

import logging
import uuid
from typing import List


from app.config import settings
from app.services.report_generator import generate_pdf
from app.services.scheduler import check_due_schedules, execute_schedule
from app.tasks.celery_app import celery_app
from services.shared import rls
from services.shared.utils.database import create_engine, get_session_factory

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def generate_report_task(self, report_id: str) -> bool:
    """Celery task wrapper for PDF generation.

    Because *generate_pdf* is async we need to spin up an event loop.
    """
    import asyncio

    rid = uuid.UUID(report_id)

    async def _run() -> bool:
        # app.database's module-level `engine`/`SessionLocal` are built for
        # a FastAPI process: created once, reused forever, inside a single
        # long-lived event loop. Celery is the opposite  -  each task call
        # gets its own asyncio.run() event loop, and with --pool=threads
        # potentially a different OS thread each time. SQLAlchemy's async
        # engine ties its greenlet bridge to whichever loop/thread first
        # touched it, so reusing the shared singleton across tasks raised
        # "InterfaceError: another operation in progress" (stale pooled
        # connection) and, after disposing, "MissingGreenlet" (the engine's
        # own bridge state still didn't match the current loop/thread).
        # Building a fresh engine inside this task's own loop and disposing
        # it before returning avoids both failure modes entirely.
        task_engine = create_engine(str(settings.database_url))
        task_session_factory = get_session_factory(task_engine)
        try:
            async with task_session_factory() as session:
                async with session.begin():
                    result = await generate_pdf(rid, session)
                await session.commit()
                return result
        finally:
            await task_engine.dispose()

    try:
        with rls.system_context():  # trusted worker; RLS system context
            return asyncio.run(_run())
    except Exception as exc:
        logger.exception("generate_report_task failed for %s", report_id)
        raise self.retry(exc=exc)


@celery_app.task
def check_scheduled_reports_task() -> List[str]:
    """Beat task: find due schedules, create report records, enqueue generation.

    Returns the list of newly-created report IDs.
    """
    import asyncio

    async def _run() -> List[str]:
        # Same reasoning as generate_report_task above  -  fresh engine per
        # task invocation, disposed before this task's event loop closes.
        task_engine = create_engine(str(settings.database_url))
        task_session_factory = get_session_factory(task_engine)

        created_ids: List[str] = []
        try:
            async with task_session_factory() as session:
                async with session.begin():
                    due = await check_due_schedules(session)
                    for run in due:
                        report = await execute_schedule(run, session)
                        created_ids.append(str(report.id))
                await session.commit()
        finally:
            await task_engine.dispose()

        # Enqueue PDF generation for each new report (outside the tx)
        for rid in created_ids:
            generate_report_task.apply_async(args=[rid], queue="reports")

        return created_ids

    try:
        with rls.system_context():  # trusted worker; RLS system context
            return asyncio.run(_run())
    except Exception:
        logger.exception("check_scheduled_reports_task failed")
        return []


@celery_app.task
def apply_report_retention_task() -> dict:
    """Beat task: delete reports older than the platform retention policy."""
    import asyncio

    from app.services import retention

    async def _run() -> dict:
        task_engine = create_engine(str(settings.database_url))
        try:
            async with get_session_factory(task_engine)() as session:
                return await retention.apply(session)
        finally:
            await task_engine.dispose()

    try:
        with rls.system_context():
            return asyncio.run(_run())
    except Exception:
        logger.exception("apply_report_retention_task failed")
        return {}


@celery_app.task
def purge_deactivated_clients_task() -> dict:
    """Beat task (daily): permanently delete clients whose retention period has ended.

    See services/shared/client_retention.py. Each client is purged in its
    own transaction; a failure leaves that client for the next run.
    """
    import asyncio

    import redis.asyncio as redis_async

    from services.shared import client_retention

    async def _run() -> dict:
        # A fresh Redis client per run: each run has its own event loop.
        redis_client = redis_async.from_url(settings.session_redis_url, decode_responses=True)
        meta_engine = create_engine(str(settings.database_url))
        metrics_engine = create_engine(str(settings.metrics_database_url))
        try:
            remover = client_retention.minio_remover(
                settings.minio_endpoint, settings.minio_access_key, settings.minio_secret_key)
            return await client_retention.purge_due(
                get_session_factory(meta_engine), get_session_factory(metrics_engine),
                remove_object=remover, redis_client=redis_client)
        finally:
            await redis_client.aclose()
            await meta_engine.dispose()
            await metrics_engine.dispose()

    try:
        with rls.system_context():
            return asyncio.run(_run())
    except Exception:
        logger.exception("purge_deactivated_clients_task failed")
        return {}
