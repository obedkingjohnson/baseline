"""Generated reports older than the platform retention period are removed."""
import asyncio
import uuid

from services.shared import testing


def _apply(removed):
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.config import settings
    from app.services import retention
    from services.shared import platform_settings as ps, rls

    def remove(path):
        if path.endswith("broken.pdf"):
            raise OSError("minio down")
        removed.append(path)

    async def go():
        ps.forget()
        engine = create_async_engine(str(settings.database_url), poolclass=NullPool)
        try:
            with rls.system_context():
                async with AsyncSession(engine) as s:
                    return await retention.apply(s, remove_file=remove)
        finally:
            await engine.dispose()
    return asyncio.run(go())


def test_report_retention():
    testing.owner_sql("CREATE TABLE IF NOT EXISTS platform_settings (key VARCHAR(100) PRIMARY KEY, value JSONB NOT NULL, "
                      "updated_by UUID NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())")
    testing.owner_sql("GRANT SELECT ON platform_settings TO baseline_app")
    tpl = testing.owner_sql("SELECT id FROM report_templates LIMIT 1", fetch=True)[0]["id"]
    cid = uuid.uuid4()
    ids = [uuid.uuid4() for _ in range(3)]
    for rid, age, path in ((ids[0], "900 days", "reports/old.pdf"), (ids[1], "900 days", "reports/broken.pdf"),
                           (ids[2], "5 days", "reports/new.pdf")):
        testing.owner_sql("INSERT INTO reports (id, client_id, template_id, parameters, status, minio_path, created_at, updated_at) "
                          f"VALUES ($1, $2, $3, '{{}}', 'completed', $4, now() - interval '{age}', now())",
                          rid, cid, tpl, path)
    testing.owner_sql("INSERT INTO platform_settings (key, value) VALUES ('retention_policy', '{\"reports_days\": 0}') "
                      "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value")
    assert _apply([])["reports_deleted"] == 0
    testing.owner_sql("UPDATE platform_settings SET value = '{\"reports_days\": 730}' WHERE key = 'retention_policy'")
    removed = []
    res = _apply(removed)
    assert res["reports_deleted"] >= 2 and res["files_failed"] >= 1 and "reports/old.pdf" in removed
    left = testing.owner_sql("SELECT id FROM reports WHERE client_id=$1", cid, fetch=True)
    assert [r["id"] for r in left] == [ids[2]]


def test_beat_schedule_has_retention():
    from app.tasks.celery_app import celery_app

    names = {v["task"] for v in celery_app.conf.beat_schedule.values()}
    assert "app.tasks.report_tasks.apply_report_retention_task" in names
