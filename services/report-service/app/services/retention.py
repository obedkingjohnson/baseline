"""Generated report retention (Settings > Security > Data retention).

Reports older than ``reports_days`` from the platform retention policy are
deleted with their files in MinIO. 0 keeps everything. Runs daily from
Celery beat (app.tasks.report_tasks.apply_report_retention_task).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import select

from app.models.report import Report
from services.shared import platform_settings as ps

logger = logging.getLogger("report.retention")


def _minio_remover() -> Callable[[str], None]:
    from minio import Minio  # type: ignore[import-untyped]

    from app.config import settings

    client = Minio(settings.minio_endpoint, access_key=settings.minio_access_key,
                   secret_key=settings.minio_secret_key, secure=False)

    def remove(path: str) -> None:
        bucket, name = path.split("/", 1)
        client.remove_object(bucket, name)
    return remove


async def apply(session, now: Optional[datetime] = None,
                remove_file: Optional[Callable[[str], None]] = None) -> dict:
    rules = await ps.load(session, ps.RETENTION_KEY, ps.RETENTION_DEFAULTS, fresh=True)
    days = int(rules.get("reports_days") or 0)
    result = {"reports_days": days, "reports_deleted": 0, "files_failed": 0}
    if days <= 0:
        return result
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    old = (await session.execute(select(Report).where(Report.created_at < cutoff))).scalars().all()
    remover = remove_file
    for report in old:
        if report.minio_path:
            try:
                remover = remover or _minio_remover()
                remover(report.minio_path)
            except Exception as exc:  # orphaned file is logged, record still goes
                result["files_failed"] += 1
                logger.warning("Could not remove %s: %s", report.minio_path, exc)
        await session.delete(report)
        result["reports_deleted"] += 1
    await session.commit()
    logger.info("Report retention applied: %s", result)
    return result
