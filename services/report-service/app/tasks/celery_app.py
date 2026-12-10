"""Celery application factory for report-service."""
from __future__ import annotations

from celery import Celery  # type: ignore[import-untyped]
from celery.schedules import crontab  # type: ignore[import-untyped]

from app.config import settings

celery_app = Celery(
    "report_service",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.report_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    task_publish_retry=True,
    # Celery's implicit default queue is literally named "celery"  -  but the
    # worker is started with --queues=default,upload,reports and never
    # listens to that name, so anything published without an explicit
    # queue silently piled up unconsumed. Route report tasks to "reports",
    # which the worker does listen to.
    task_default_queue="reports",
    beat_schedule={
        "check_schedules_every_5m": {
            "task": "app.tasks.report_tasks.check_scheduled_reports_task",
            "schedule": 300.0,  # 5 minutes in seconds
        },
        "apply_report_retention_daily": {
            "task": "app.tasks.report_tasks.apply_report_retention_task",
            "schedule": 86400.0,
        },
        # Client data retention: a fixed daily time, so a beat restart
        # (every deploy) never pushes the run back by another 24 hours.
        "purge_deactivated_clients_daily": {
            "task": "app.tasks.report_tasks.purge_deactivated_clients_task",
            "schedule": crontab(hour=3, minute=30),
        },
    },
)