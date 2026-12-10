"""Client data retention purge (services/shared/client_retention.py).

Every table linked to a client is seeded for several clients: one whose
retention has ended, one still inside it and one active. The purge must
remove every row and file of the first only, keep its audit history, and be
safe to run again.
"""
import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from services.shared import client_retention as cr, testing


def _columns(table: str, db: str = "baseline_metadata"):
    return testing.owner_sql(
        "SELECT column_name, data_type, udt_name, character_maximum_length AS maxlen, is_nullable,"
        " column_default FROM information_schema.columns WHERE table_schema = 'public' AND table_name = $1"
        " ORDER BY ordinal_position", table, db=db, fetch=True)


def _filler(col) -> str:
    dt, udt = col["data_type"], col["udt_name"]
    if dt == "uuid":
        return "gen_random_uuid()"
    if dt in ("character varying", "text", "character"):
        n = min(col["maxlen"] or 24, 24)
        return f"left(md5(random()::text), {n})"
    if dt in ("integer", "bigint", "smallint", "double precision", "numeric", "real"):
        return "1"
    if dt == "boolean":
        return "false"
    if dt.startswith("timestamp") or dt == "date":
        return "now()"
    if dt in ("jsonb", "json"):
        return f"'{{}}'::{dt}"
    if dt == "ARRAY":
        return f"'{{}}'::{udt[1:]}[]"
    if dt == "USER-DEFINED":
        return (f"(SELECT enumlabel::{udt} FROM pg_enum WHERE enumtypid = '{udt}'::regtype"
                f" ORDER BY enumsortorder LIMIT 1)")
    raise AssertionError(f"no filler for {col['column_name']} {dt}")


def seed(table: str, db: str = "baseline_metadata", **values):
    """Insert one row: the given values plus a filler for every other required column."""
    columns = _columns(table, db)
    cols, exprs, args = [], [], []
    for col in columns:
        name = col["column_name"]
        if name in values:
            value = values[name]
            if col["data_type"] in ("jsonb", "json"):
                value = json.dumps(value)
            elif isinstance(value, uuid.UUID) and col["data_type"] != "uuid":
                value = str(value)
            args.append(value)
            cast = col["udt_name"][1:] + "[]" if col["data_type"] == "ARRAY" else col["udt_name"]
            cols.append(name)
            exprs.append(f"${len(args)}::{cast}")
        elif col["is_nullable"] == "NO" and col["column_default"] is None:
            cols.append(name)
            exprs.append(_filler(col))
    assert set(values) <= set(cols), (table, set(values) - set(cols))
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(exprs)})"
    if any(c["column_name"] == "id" for c in columns):
        return testing.owner_sql(sql + " RETURNING id", *args, db=db, fetch=True)[0]["id"]
    testing.owner_sql(sql, *args, db=db)
    return None


def seed_client(name: str, *, active: bool, purge_after=None) -> dict:
    now = datetime.now(timezone.utc)
    c = seed("clients", name=name, is_active=active,
             deactivated_at=None if active else now - timedelta(days=61), purge_after=purge_after)
    bu = seed("business_units", client_id=c)
    sg = seed("system_groups", business_unit_id=bu)
    a = seed("assets", tenant_id=c, system_group_id=sg, hostname=f"{name}-host")
    u = seed("users", client_id=c, email=f"{uuid.uuid4().hex[:8]}@{name.lower()}.test")
    s_cid, s_aid = str(c), str(a)

    alert = seed("alerts", client_id=c, asset_id=a)
    seed("alert_timeline", alert_id=alert)
    rule = seed("metric_alert_rules", client_id=c)
    seed("metric_alert_states", rule_id=rule, client_id=c, asset_id=a)
    seed("metric_silences", rule_id=rule, client_id=c)
    seed("maintenance_windows", client_id=c, starts_at=now, ends_at=now + timedelta(hours=1))
    for t in ("oncall_schedules", "alert_policies", "health_rules",
              "check_results", "synthetic_checks", "discovered_hosts", "live_logs",
              "report_layouts", "enrolment_tokens", "collection_client_settings",
              "rulebooks", "workspace_report_templates", "member_invites", "custom_roles"):
        seed(t, client_id=c)
    seed("live_dashboards", owner_id=u)  # a client user's personal dashboard
    seed("health_scores", asset_id=a)
    template = testing.owner_sql("SELECT id FROM report_templates LIMIT 1", fetch=True)
    template = template[0]["id"] if template else seed("report_templates")
    schedule = seed("report_schedules", client_id=c, template_id=template)
    seed("reports", client_id=c, template_id=template, schedule_id=schedule,
         minio_path=f"reports/{s_cid}.pdf")
    upload = seed("upload_records", client_id=s_cid, asset_id=s_aid, minio_path=f"uploads/{s_cid}/data")
    seed("output_file_analyses", upload_id=upload, tenant_id=c, asset_id=a)
    seed("collection_samples", client_id=c, asset_id=a)
    seed("asset_agents", client_id=c, asset_id=a)
    seed("asset_collection_settings", client_id=c, asset_id=a)
    seed("collection_preferences", client_id=c, user_id=u)
    seed("scripts", client_id=c, minio_path=f"scripts/{s_cid}/v1/run.sh")
    seed("api_keys", client_id=c, user_id=u)
    seed("user_consents", client_id=c, user_id=u)
    # Audit history written while the client was live, by one of its users.
    audit = seed("audit_logs", tenant_id=c, user_id=u, user_email=f"history@{name.lower()}.test",
                 resource_type="client", details={"note": "history"})

    # Metrics database.
    seed("metric_asset_tenants", db="baseline_metrics", asset_id=a, client_id=c)
    for t in ("metric_readings", "metric_baselines"):
        seed(t, db="baseline_metrics", asset_id=a)
    testing.owner_sql("INSERT INTO live_samples (time, asset_id, metric, series_key, value)"
                      " VALUES (now() - interval '10 days', $1, 'cpu', '', 1), (now(), $1, 'cpu', '', 2)",
                      a, db="baseline_metrics")
    testing.owner_sql("INSERT INTO live_processes (time, asset_id, pid, name, cpu_pct, mem_pct, rss_bytes)"
                      " VALUES (now(), $1, 1, 'init', 1, 1, 1)", a, db="baseline_metrics")
    for view in ("live_samples_5m", "live_samples_1h"):
        testing.owner_sql(f"CALL refresh_continuous_aggregate('{view}', NULL, NULL)", db="baseline_metrics")

    from minio import Minio

    m = Minio("minio.test")
    for path in (f"reports/{s_cid}.pdf", f"uploads/{s_cid}/data", f"scripts/{s_cid}/v1/run.sh"):
        bucket, key = path.split("/", 1)
        m.make_bucket(bucket)
        m.put_object(bucket, key, b"x", 1)
    return {"client": s_cid, "asset": s_aid, "user": str(u), "audit": audit, "name": name}


METRIC_TABLES = ("metric_asset_tenants", "metric_readings", "metric_baselines", "live_samples",
                 "live_processes", "live_samples_5m", "live_samples_1h")


def linked_counts(ids: dict) -> dict:
    """Rows still linked to the client, per purge step and metric table."""
    from sqlalchemy.ext.asyncio import create_async_engine

    params = {"c": ids["client"], "cs": ids["client"], "assets": [ids["asset"]],
              "asset_strs": [ids["asset"]], "users": [ids["user"]]}
    bind = cr._binder(params)

    async def go():
        engine = create_async_engine(os.environ["MIGRATION_DATABASE_URL"])
        try:
            async with engine.connect() as conn:
                return {t: (await conn.execute(*bind(f"SELECT count(*) FROM {t} WHERE {w}"))).scalar()
                        for t, w in cr.PURGE_STEPS}
        finally:
            await engine.dispose()

    counts = asyncio.run(go())
    for t in METRIC_TABLES:
        counts["metrics." + t] = testing.owner_sql(
            f"SELECT count(*) AS n FROM {t} WHERE asset_id = $1", uuid.UUID(ids["asset"]),
            db="baseline_metrics", fetch=True)[0]["n"]
    return counts


def objects(ids: dict) -> set:
    from minio import Minio

    return {f"{b}/{n}" for (b, n) in Minio("x").objects if ids["client"] in n}


def run_purge(remove=None, now=None):
    from minio import Minio

    from app.config import settings
    from services.shared import rls
    from services.shared.utils.database import create_engine, get_session_factory

    def default_remove(path):
        bucket, key = path.split("/", 1)
        Minio("x").remove_object(bucket, key)

    async def go():
        import redis.asyncio as redis_async

        meta = create_engine(str(settings.database_url))
        metrics = create_engine(str(settings.metrics_database_url))
        r = redis_async.from_url(os.environ["TEST_REDIS_URL"], decode_responses=True)
        try:
            return await cr.purge_due(get_session_factory(meta), get_session_factory(metrics),
                                      remove_object=remove or default_remove, redis_client=r, now=now)
        finally:
            await r.aclose()
            await meta.dispose()
            await metrics.dispose()

    with rls.system_context():
        return asyncio.run(go())


@pytest.fixture(scope="module")
def clients():
    now = datetime.now(timezone.utc)
    due = seed_client("Due" + uuid.uuid4().hex[:4], active=False, purge_after=now - timedelta(hours=1))
    waiting = seed_client("Wait" + uuid.uuid4().hex[:4], active=False, purge_after=now + timedelta(days=5))
    live = seed_client("Live" + uuid.uuid4().hex[:4], active=True)
    return due, waiting, live


def test_seed_covers_every_purge_step(clients):
    due, _, _ = clients
    missing = [t for t, n in linked_counts(due).items() if not n]
    assert not missing, f"seed left these empty: {missing}"
    assert len(objects(due)) == 3


def test_purge_deletes_due_client_and_keeps_others_and_audit(clients):
    due, waiting, live = clients
    before_wait, before_live = linked_counts(waiting), linked_counts(live)

    report = run_purge()
    assert [p["client_id"] for p in report["purged"]] == [due["client"]], report
    assert not report["failed"]

    assert {t: n for t, n in linked_counts(due).items() if n} == {}
    assert objects(due) == set()
    assert linked_counts(waiting) == before_wait and linked_counts(live) == before_live
    assert len(objects(waiting)) == 3 and len(objects(live)) == 3

    # Audit history survives: the user link is cleared, the e-mail stays.
    kept = testing.owner_sql("SELECT user_id, user_email FROM audit_logs WHERE id = $1", due["audit"], fetch=True)
    assert kept and kept[0]["user_id"] is None and kept[0]["user_email"].startswith("history@")
    final = testing.owner_sql(
        "SELECT action::text AS action, resource_type, details FROM audit_logs"
        " WHERE tenant_id = $1 AND details->>'event' = 'client_purged'", uuid.UUID(due["client"]), fetch=True)
    assert len(final) == 1 and final[0]["action"] == "DELETE" and final[0]["resource_type"] == "client"
    details = json.loads(final[0]["details"])
    assert details["client_name"] == due["name"]
    assert details["objects_deleted"] == 3
    assert details["rows_deleted"]["clients"] == 1 and details["rows_deleted"]["assets"] == 1
    assert details["metric_rows_deleted"]["live_samples"] == 2


def test_purge_is_idempotent(clients):
    report = run_purge()
    assert report["purged"] == [] and report["failed"] == []


def test_purge_skips_clients_not_yet_due_until_they_are(clients):
    _, waiting, _ = clients
    report = run_purge(now=datetime.now(timezone.utc) + timedelta(days=6))
    assert [p["client_id"] for p in report["purged"]] == [waiting["client"]]
    assert {t: n for t, n in linked_counts(waiting).items() if n} == {}


def test_a_failed_file_delete_keeps_the_client_for_the_next_run():
    stuck = seed_client("Stuck" + uuid.uuid4().hex[:4], active=False,
                        purge_after=datetime.now(timezone.utc) - timedelta(minutes=5))

    def broken(path):
        raise OSError("storage unavailable")

    report = run_purge(remove=broken)
    assert [f["client_id"] for f in report["failed"]] == [stuck["client"]]
    assert linked_counts(stuck)["clients"] == 1
    assert run_purge()["purged"][0]["client_id"] == stuck["client"]
    assert linked_counts(stuck)["clients"] == 0


def test_restored_client_is_never_purged():
    c = seed_client("Back" + uuid.uuid4().hex[:4], active=True,
                    purge_after=datetime.now(timezone.utc) - timedelta(days=1))
    assert run_purge()["purged"] == []
    assert linked_counts(c)["clients"] == 1


def test_purge_reconciles_redis_flags():
    import redis as redis_sync

    r = redis_sync.from_url(os.environ["TEST_REDIS_URL"], decode_responses=True)
    gone = cr.deactivated_key(str(uuid.uuid4()))
    r.set(gone, "1")
    c = seed_client("Flag" + uuid.uuid4().hex[:4], active=False,
                    purge_after=datetime.now(timezone.utc) + timedelta(days=30))
    r.delete(cr.deactivated_key(c["client"]))
    run_purge()
    assert not r.exists(gone)
    assert r.exists(cr.deactivated_key(c["client"]))


def test_metric_purge_function_needs_system_context():
    import asyncpg

    from app.config import settings

    async def go():
        conn = await asyncpg.connect(str(settings.metrics_database_url).replace("+asyncpg", ""))
        try:
            await conn.fetchval("SELECT public.baseline_purge_client_metrics(gen_random_uuid(), ARRAY[]::uuid[])")
        finally:
            await conn.close()

    with pytest.raises(asyncpg.InsufficientPrivilegeError, match="system context"):
        asyncio.run(go())


def test_beat_runs_the_purge_daily_and_the_task_works():
    from celery.schedules import crontab

    from app.tasks.celery_app import celery_app
    from app.tasks.report_tasks import purge_deactivated_clients_task

    entry = celery_app.conf.beat_schedule["purge_deactivated_clients_daily"]
    assert entry["task"] == "app.tasks.report_tasks.purge_deactivated_clients_task"
    assert isinstance(entry["schedule"], crontab)
    due = seed_client("Task" + uuid.uuid4().hex[:4], active=False,
                      purge_after=datetime.now(timezone.utc) - timedelta(minutes=1))
    result = purge_deactivated_clients_task()
    assert due["client"] in [p["client_id"] for p in result["purged"]], result
    assert linked_counts(due)["clients"] == 0


def test_scheduled_reports_pause_for_deactivated_clients():
    from app.config import settings
    from app.services.scheduler import check_due_schedules
    from services.shared import rls
    from services.shared.utils.database import create_engine, get_session_factory

    paused = seed_client("Pause" + uuid.uuid4().hex[:4], active=False,
                         purge_after=datetime.now(timezone.utc) + timedelta(days=30))
    testing.owner_sql("UPDATE report_schedules SET is_active = true, next_run_at = now() - interval '1 hour'"
                      " WHERE client_id = $1", uuid.UUID(paused["client"]))

    async def go():
        engine = create_engine(str(settings.database_url))
        try:
            async with get_session_factory(engine)() as s:
                return [str(r.client_id) for r in await check_due_schedules(s)]
        finally:
            await engine.dispose()

    with rls.system_context():
        assert paused["client"] not in asyncio.run(go())
    testing.owner_sql("UPDATE clients SET is_active = true WHERE id = $1", uuid.UUID(paused["client"]))
    with rls.system_context():
        assert paused["client"] in asyncio.run(go())
