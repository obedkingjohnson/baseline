"""Client data retention: deactivate, restore and purge.

Deactivating a client starts a retention period of ``RETENTION_DAYS`` days
(``CLIENT_RETENTION_DAYS``, default 60). Until ``purge_after`` the client can
be restored. After it, the daily purge job (report-service Celery beat,
``app.tasks.report_tasks.purge_deactivated_clients_task``) permanently
deletes every row linked to the client in both databases and its objects in
MinIO, then the client itself. Audit log rows are kept: ``audit_logs`` has no
foreign key to ``clients`` and its ``user_id`` foreign key is ON DELETE SET
NULL, so the rows survive with the e-mail address they already carry. A
final "client purged" audit row records the name and the counts.

While a client is deactivated:

* ``clients.is_active`` is false; ``deactivated_at``, ``deactivated_by`` and
  ``purge_after`` are set.
* Its collection enrolment tokens and agent credentials are revoked.
* The Redis key ``auth:client_deactivated:<client id>`` makes every service
  reject access tokens that carry the client (see ``token_denylist``), and
  auth-service refuses to issue new ones (``baseline_client_is_active``).
* Background workers skip it (alert evaluation, escalation and
  notifications, scheduled reports, stale check-in alerts) and default lists
  and dashboard figures leave it out (``INACTIVE_CLIENT_IDS_SQL``).
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Optional

from sqlalchemy import text

logger = logging.getLogger("baseline.client_retention")


def _retention_days() -> int:
    raw = (os.getenv("CLIENT_RETENTION_DAYS") or "").strip()
    try:
        return max(1, int(raw)) if raw else 60
    except ValueError:
        return 60


# The one place the retention period is defined.
RETENTION_DAYS = _retention_days()

DEACTIVATED_PREFIX = "auth:client_deactivated"

# Use as ``... NOT IN (INACTIVE_CLIENT_IDS_SQL)`` to leave deactivated clients out.
INACTIVE_CLIENT_IDS_SQL = "SELECT id FROM clients WHERE is_active IS FALSE"


def inactive_clients_select():
    """SQLAlchemy subquery of deactivated client ids, for ``col.not_in(...)``."""
    import sqlalchemy as sa

    return (sa.select(sa.column("id", PGUUIDType()))
            .select_from(sa.table("clients"))
            .where(sa.column("is_active").is_(False)))


def PGUUIDType():
    from sqlalchemy.dialects.postgresql import UUID as PGUUID

    return PGUUID(as_uuid=True)


def purge_after(deactivated_at: datetime) -> datetime:
    return deactivated_at + timedelta(days=RETENTION_DAYS)


def deactivated_key(client_id: str) -> str:
    return f"{DEACTIVATED_PREFIX}:{client_id}"


# ---------------------------------------------------------------------------
# Database objects (created by core-service app.migrate as the table owner)
# ---------------------------------------------------------------------------
CLIENT_COLUMNS_DDL = (
    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS deactivated_at TIMESTAMPTZ NULL",
    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS deactivated_by UUID NULL",
    "ALTER TABLE clients ADD COLUMN IF NOT EXISTS purge_after TIMESTAMPTZ NULL",
    "CREATE INDEX IF NOT EXISTS ix_clients_purge_after ON clients (purge_after) WHERE purge_after IS NOT NULL",
)

# auth-service must know whether a user's client is active before it signs
# them in, at a moment when the request has no tenant context yet (RLS would
# hide the row). This narrow owner function answers only that question.
CLIENT_ACTIVE_FUNCTION = """
CREATE OR REPLACE FUNCTION public.baseline_client_is_active(p_client uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $fn$
    SELECT coalesce((SELECT is_active FROM public.clients WHERE id = p_client), TRUE)
$fn$
"""
# On a first install the app role does not exist yet; the migrate runner's
# "GRANT EXECUTE ON ALL FUNCTIONS" then covers it right after.
CLIENT_ACTIVE_FUNCTION_GRANTS = (
    "REVOKE ALL ON FUNCTION public.baseline_client_is_active(uuid) FROM PUBLIC",
    """DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'baseline_app') THEN
            GRANT EXECUTE ON FUNCTION public.baseline_client_is_active(uuid) TO baseline_app;
        END IF;
    END $$""",
)

# The app role cannot touch the raw metric tables (see live_schema), so the
# purge goes through one owner function, callable only in the system context.
# It also clears the continuous aggregate materializations, which a delete on
# the raw hypertable leaves behind outside the refresh window.
METRICS_PURGE_FUNCTION = """
CREATE OR REPLACE FUNCTION public.baseline_purge_client_metrics(p_client uuid, p_assets uuid[])
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $fn$
DECLARE
    ids uuid[];
    t text;
    n bigint;
    total jsonb := '{}'::jsonb;
    mat record;
BEGIN
    IF NOT public.baseline_is_system() THEN
        RAISE EXCEPTION 'client metric purge needs the system context' USING ERRCODE = '42501';
    END IF;
    SELECT coalesce(array_agg(DISTINCT x), '{}'::uuid[]) INTO ids FROM (
        SELECT unnest(coalesce(p_assets, '{}'::uuid[])) AS x
        UNION SELECT asset_id FROM public.metric_asset_tenants WHERE client_id = p_client
    ) s;
    FOREACH t IN ARRAY ARRAY['live_samples', 'live_processes', 'metric_readings',
                             'metric_aggregates', 'metrics', 'metric_baselines'] LOOP
        IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'
                   AND table_name = t AND column_name = 'asset_id') THEN
            EXECUTE format('DELETE FROM public.%I WHERE asset_id = ANY($1)', t) USING ids;
            GET DIAGNOSTICS n = ROW_COUNT;
            total := total || jsonb_build_object(t, n);
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        FOR mat IN SELECT view_name, materialization_hypertable_schema AS s,
                          materialization_hypertable_name AS m
                   FROM timescaledb_information.continuous_aggregates LOOP
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = mat.s
                       AND table_name = mat.m AND column_name = 'asset_id') THEN
                EXECUTE format('DELETE FROM %I.%I WHERE asset_id = ANY($1)', mat.s, mat.m) USING ids;
                GET DIAGNOSTICS n = ROW_COUNT;
                total := total || jsonb_build_object(mat.view_name, n);
            END IF;
        END LOOP;
    END IF;
    DELETE FROM public.metric_asset_tenants WHERE client_id = p_client OR asset_id = ANY(ids);
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN total || jsonb_build_object('metric_asset_tenants', n);
END
$fn$
"""
METRICS_PURGE_FUNCTION_GRANTS = (
    "REVOKE ALL ON FUNCTION public.baseline_purge_client_metrics(uuid, uuid[]) FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION public.baseline_purge_client_metrics(uuid, uuid[]) TO baseline_app",
)


# ---------------------------------------------------------------------------
# Checks used by the services
# ---------------------------------------------------------------------------
async def client_is_active(session, client_id: Optional[str]) -> bool:
    """True unless the client exists and is deactivated. Works without a tenant context."""
    if not client_id:
        return True
    # core-service's migrate creates the function; until it has run once
    # (first start, auth-only test database) there is nothing to block.
    if not (await session.execute(text(
            "SELECT to_regprocedure('public.baseline_client_is_active(uuid)') IS NOT NULL"))).scalar():
        return True
    return bool((await session.execute(
        text("SELECT public.baseline_client_is_active(CAST(:c AS uuid))"), {"c": str(client_id)}
    )).scalar())


async def mark_deactivated(redis_client, client_id: str) -> None:
    # No expiry: removed on restore or purge, and re-set by the daily job.
    await redis_client.set(deactivated_key(client_id), f"{time.time():.3f}")


async def clear_deactivated(redis_client, client_id: str) -> None:
    await redis_client.delete(deactivated_key(client_id))


# ---------------------------------------------------------------------------
# Purge
# ---------------------------------------------------------------------------
# (table, WHERE clause) in dependency order. Parameters: :c client uuid,
# :cs client id as text, :assets uuid[], :asset_strs text[], :users uuid[].
# Every table is deleted explicitly, including the ones a foreign key would
# cascade, so the counts in the audit row are complete and nothing depends
# on a cascade that a table never had (most tables have no FK to clients).
_ALERTS_OF_CLIENT = "SELECT id FROM alerts WHERE client_id = :c OR asset_id = ANY(:assets)"
_RULES_OF_CLIENT = "SELECT id FROM metric_alert_rules WHERE client_id = :c OR asset_id = ANY(:assets)"
_UPLOADS_OF_CLIENT = "SELECT id FROM upload_records WHERE client_id = :cs OR asset_id = ANY(:asset_strs)"
PURGE_STEPS: tuple[tuple[str, str], ...] = (
    # alert-service
    ("alert_timeline", f"alert_id IN ({_ALERTS_OF_CLIENT})"),
    ("alerts", "client_id = :c OR asset_id = ANY(:assets)"),
    ("metric_alert_states", f"client_id = :c OR asset_id = ANY(:assets) OR rule_id IN ({_RULES_OF_CLIENT})"),
    ("metric_silences", f"client_id = :c OR asset_id = ANY(:assets) OR rule_id IN ({_RULES_OF_CLIENT})"),
    ("metric_alert_rules", "client_id = :c OR asset_id = ANY(:assets)"),
    ("maintenance_windows", "client_id = :c OR asset_id = ANY(:assets)"),
    ("oncall_schedules", "client_id = :c"),
    ("alert_policies", "client_id = :c"),
    # analytics-service
    ("health_rules", "client_id = :c"),
    ("check_results", "client_id = :c"),
    ("synthetic_checks", "client_id = :c OR asset_id = ANY(:assets)"),
    ("discovered_hosts", "client_id = :c OR asset_id = ANY(:assets)"),
    ("live_logs", "client_id = :c OR asset_id = ANY(:assets)"),
    ("live_dashboards", "client_id = :c OR owner_id = ANY(:users)"),
    ("health_scores", "asset_id = ANY(:assets)"),
    # report-service
    ("reports", "client_id = :c"),
    ("report_schedules", "client_id = :c"),
    ("report_layouts", "client_id = :c"),
    # upload-service
    ("output_file_analyses", f"tenant_id = :c OR asset_id = ANY(:assets) OR upload_id IN ({_UPLOADS_OF_CLIENT})"),
    ("upload_records", "client_id = :cs OR asset_id = ANY(:asset_strs)"),
    # core-service: collection
    ("collection_samples", "client_id = :c OR asset_id = ANY(:assets)"),
    ("asset_agents", "client_id = :c OR asset_id = ANY(:assets)"),
    ("asset_collection_settings", "client_id = :c OR asset_id = ANY(:assets)"),
    ("enrolment_tokens", "client_id = :c"),
    ("collection_client_settings", "client_id = :c"),
    ("collection_preferences", "client_id = :c OR user_id = ANY(:users)"),
    # core-service: workspace. scripts.client_id is ON DELETE SET NULL, so
    # without this step the client's private scripts would become shared
    # reference scripts visible to every tenant.
    ("scripts", "client_id = :c"),
    ("rulebooks", "client_id = :c"),
    ("workspace_report_templates", "client_id = :c"),
    # core-service: hierarchy
    ("assets", "tenant_id = :c"),
    ("system_groups", "business_unit_id IN (SELECT id FROM business_units WHERE client_id = :c)"),
    ("business_units", "client_id = :c"),
    # auth-service. Deleting users sets audit_logs.user_id to NULL (FK ON
    # DELETE SET NULL); the audit rows and their user_email stay.
    ("api_keys", "client_id = :c OR user_id = ANY(:users)"),
    ("user_consents", "client_id = :c OR user_id = ANY(:users)"),
    ("member_invites", "client_id = :c"),
    ("users", "client_id = :c"),
    ("custom_roles", "client_id = :c"),
    ("clients", "id = :c"),
)

# Columns holding "bucket/key" MinIO paths of the client's files.
OBJECT_QUERIES: tuple[str, ...] = (
    f"SELECT minio_path FROM upload_records WHERE minio_path IS NOT NULL AND id IN ({_UPLOADS_OF_CLIENT})",
    "SELECT minio_path FROM reports WHERE minio_path IS NOT NULL AND client_id = :c",
    "SELECT minio_path FROM scripts WHERE minio_path IS NOT NULL AND client_id = :c",
)


def minio_remover(endpoint: str, access_key: str, secret_key: str,
                  secure: bool = False) -> Callable[[str], None]:
    """Delete one "bucket/key" object. A missing object counts as deleted."""
    from minio import Minio  # type: ignore[import-untyped]
    from minio.error import S3Error  # type: ignore[import-untyped]

    client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=secure)

    def remove(path: str) -> None:
        bucket, _, name = path.partition("/")
        if not bucket or not name:
            return
        try:
            client.remove_object(bucket, name)
        except S3Error as exc:
            if exc.code not in ("NoSuchKey", "NoSuchBucket", "NoSuchObject"):
                raise
    return remove


async def _existing_tables(session, names: Iterable[str]) -> set[str]:
    rows = (await session.execute(text(
        "SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace"
        " AND c.relkind IN ('r', 'p') AND c.relname = ANY(:n)"), {"n": list(names)})).scalars().all()
    return set(rows)


async def due_clients(session, now: datetime) -> list[str]:
    return [str(r) for r in (await session.execute(text(
        "SELECT id FROM clients WHERE is_active IS FALSE AND purge_after IS NOT NULL"
        " AND purge_after <= :now ORDER BY purge_after"), {"now": now})).scalars().all()]


async def purge_client(meta_session, metrics_session, client_id: str, *,
                       remove_object: Optional[Callable[[str], None]] = None,
                       now: Optional[datetime] = None) -> Optional[dict]:
    """Permanently delete one deactivated client whose retention has ended.

    Runs in one metadata transaction that holds the client row lock, so a
    restore cannot interleave. Metric rows and MinIO objects go first: they
    are idempotent, and if one fails the metadata transaction rolls back and
    tomorrow's run tries the whole client again. Returns the summary, or
    None when there was nothing to do (already purged, restored, not due).
    """
    now = now or datetime.now(timezone.utc)
    row = (await meta_session.execute(text(
        "SELECT id, name, is_active, purge_after, deactivated_at FROM clients"
        " WHERE id = CAST(:c AS uuid) FOR UPDATE"), {"c": client_id})).mappings().first()
    if row is None:
        await meta_session.rollback()
        logger.info("Client %s is already purged", client_id)
        return None
    if row["is_active"] or row["purge_after"] is None or row["purge_after"] > now:
        await meta_session.rollback()
        logger.info("Client %s is not due for purge", client_id)
        return None

    params: dict[str, Any] = {"c": client_id, "cs": str(client_id)}
    params["assets"] = [str(a) for a in (await meta_session.execute(text(
        "SELECT id FROM assets WHERE tenant_id = CAST(:c AS uuid)"), {"c": client_id})).scalars().all()]
    params["asset_strs"] = list(params["assets"])
    params["users"] = [str(u) for u in (await meta_session.execute(text(
        "SELECT id FROM users WHERE client_id = CAST(:c AS uuid)"), {"c": client_id})).scalars().all()]

    existing = await _existing_tables(meta_session, [t for t, _ in PURGE_STEPS]
                                      + ["upload_records", "reports", "scripts"])
    bind = _binder(params)

    # 1. Metric rows (other database), idempotent.
    metric_counts: dict = {}
    if metrics_session is not None:
        metric_counts = (await metrics_session.execute(
            text("SELECT public.baseline_purge_client_metrics(CAST(:c AS uuid), CAST(:a AS uuid[]))"),
            {"c": client_id, "a": params["assets"]})).scalar() or {}
        await metrics_session.commit()

    # 2. Objects in MinIO, idempotent. Any failure stops this client.
    paths: list[str] = []
    for sql, table in zip(OBJECT_QUERIES, ("upload_records", "reports", "scripts")):
        if table in existing:
            paths += [p for p in (await meta_session.execute(*bind(sql))).scalars().all() if p]
    if paths and remove_object is None:
        raise RuntimeError("object storage is not configured; cannot purge files")
    for path in paths:
        remove_object(path)

    # 3. Metadata rows in dependency order, then the audit row, one commit.
    counts: dict[str, int] = {}
    for table, where in PURGE_STEPS:
        if table not in existing:
            continue
        result = await meta_session.execute(*bind(f"DELETE FROM {table} WHERE {where}"))
        if result.rowcount:
            counts[table] = int(result.rowcount)
    summary = {
        "event": "client_purged",
        "client_id": str(client_id),
        "client_name": row["name"],
        "deactivated_at": row["deactivated_at"].isoformat() if row["deactivated_at"] else None,
        "purge_after": row["purge_after"].isoformat(),
        "rows_deleted": counts,
        "metric_rows_deleted": metric_counts,
        "objects_deleted": len(paths),
    }
    await meta_session.execute(text(
        "INSERT INTO audit_logs (user_id, user_email, action, resource_type, resource_id, tenant_id,"
        " details, created_at) VALUES (NULL, 'system', 'DELETE', 'client', :rid, CAST(:c AS uuid),"
        " CAST(:d AS jsonb), now())"), {"rid": str(client_id), "c": client_id, "d": json.dumps(summary)})
    await meta_session.commit()
    logger.info("Purged client %s (%s): %s rows, %s objects", row["name"], client_id,
                sum(counts.values()), len(paths))
    return summary


def _binder(params: dict):
    """SQLAlchemy text() with typed parameters (uuid and text arrays)."""
    import re

    from sqlalchemy import String, bindparam
    from sqlalchemy.dialects.postgresql import ARRAY, UUID as PGUUID

    types = {"assets": ARRAY(PGUUID(as_uuid=False)), "users": ARRAY(PGUUID(as_uuid=False)),
             "asset_strs": ARRAY(String()), "c": PGUUID(as_uuid=False), "cs": String()}

    def bind(sql: str):
        used = [k for k in types if re.search(rf":{k}\b", sql)]
        stmt = text(sql).bindparams(*[bindparam(k, type_=types[k]) for k in used])
        return stmt, {k: params[k] for k in used}
    return bind


async def purge_due(meta_factory, metrics_factory=None, *,
                    remove_object: Optional[Callable[[str], None]] = None,
                    redis_client=None, now: Optional[datetime] = None) -> dict:
    """Daily job body. Call inside ``rls.system_context()``."""
    now = now or datetime.now(timezone.utc)
    report: dict[str, Any] = {"purged": [], "failed": [], "flags_refreshed": 0}
    async with meta_factory() as session:
        ids = await due_clients(session, now)
        inactive = [str(r) for r in (await session.execute(text(
            "SELECT id FROM clients WHERE is_active IS FALSE"))).scalars().all()]
    # Keep Redis in step with the database: re-assert the sign-in block for
    # every deactivated client (Redis may have restarted empty) and drop
    # blocks left for clients that are active again or gone.
    if redis_client is not None:
        try:
            for cid in inactive:
                if cid not in ids:
                    await mark_deactivated(redis_client, cid)
                    report["flags_refreshed"] += 1
            async for key in redis_client.scan_iter(match=f"{DEACTIVATED_PREFIX}:*"):
                key = key.decode() if isinstance(key, bytes) else key
                if key.rsplit(":", 1)[-1] not in inactive:
                    await redis_client.delete(key)
                    report["flags_cleared"] = report.get("flags_cleared", 0) + 1
        except Exception:
            logger.exception("Could not reconcile the client deactivation flags")
    for cid in ids:
        try:
            async with meta_factory() as meta:
                if metrics_factory is not None:
                    async with metrics_factory() as metrics:
                        summary = await purge_client(meta, metrics, cid, remove_object=remove_object, now=now)
                else:
                    summary = await purge_client(meta, None, cid, remove_object=remove_object, now=now)
            if summary:
                report["purged"].append({"client_id": cid, "client_name": summary["client_name"],
                                         "rows": sum(summary["rows_deleted"].values())})
                if redis_client is not None:
                    try:
                        await clear_deactivated(redis_client, cid)
                    except Exception:
                        logger.warning("Could not clear the deactivation flag for %s", cid)
        except Exception as exc:
            logger.exception("Purge failed for client %s; it will be retried on the next run", cid)
            report["failed"].append({"client_id": cid, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
    logger.info("Client retention purge: %s", report)
    return report
