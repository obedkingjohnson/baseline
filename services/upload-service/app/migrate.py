"""Owner-side migration for upload-service: tables, app role and RLS."""

import logging
import sys

from services.shared.migrate import owner_url, run
from services.shared.rls import column_policy
from services.shared.schema import ensure_tables
from app.models.output_file import OutputFileAnalysis
from app.models.upload import UploadRecord

logger = logging.getLogger("shp.migrate")

POLICIES = [
    # upload_records.client_id is a string column holding the client UUID.
    column_policy("upload_records", "client_id", text_column=True),
    column_policy("output_file_analyses", "tenant_id"),
]

# One-time data passes. Each flag is committed on its own, after that pass,
# so a migrate that is killed mid-way resumes instead of repeating finished work.
_JSON_FLAG = "json_collected_rescore_v1"
_RAW_FLAG = "raw_rulebook_rescore_v1"
_ARCHIVE_FLAG = "archive_raw_rescore_v1"
_CAPTURE_FLAG = "raw_capture_metrics_v1"


async def schema(engine):
    """Tables and columns only.

    Historical rescores run in ``backfill_historical_scores``, after
    ``migrate_database`` has released the shared advisory lock. Doing them
    here held ACCESS EXCLUSIVE (from ADD COLUMN) for the whole transaction
    while a second connection read ``output_file_analyses``, and held
    ``pg_advisory_lock(724001)`` for the same stretch. Postgres closes a
    session that sits idle in a transaction for 10 minutes, so the completion
    flag never committed and every other metadata migrate  -  including
    analytics-migrate  -  waited out that timeout.
    """
    await ensure_tables(engine, [UploadRecord.__table__, OutputFileAnalysis.__table__])
    from sqlalchemy import text
    async with engine.begin() as conn:
        await conn.execute(text(
            "ALTER TABLE output_file_analyses ADD COLUMN IF NOT EXISTS input_kind "
            "VARCHAR(32) NOT NULL DEFAULT 'collector_archive'"
        ))


async def backfill_historical_scores(engine):
    """Idempotent rescore of rows already stored. Safe to run more than once.

    Nothing is deleted. A pass commits each row on its own and only then
    records its flag, so an interrupted run continues from the rows still
    pending and a finished run returns without reading the files again.
    """
    from sqlalchemy import text

    async with engine.connect() as conn:
        if not (await conn.execute(text("SELECT to_regclass('public.system_settings')"))).scalar():
            logger.info("system_settings is absent; historical rescore waits for the next migrate")
            return
        if not (await conn.execute(text("SELECT to_regclass('public.output_file_analyses')"))).scalar():
            return
    if not await _flag_done(engine, _JSON_FLAG):
        await _json_pass(engine)
        await _mark_done(engine, _JSON_FLAG)
    if not await _flag_done(engine, _RAW_FLAG):
        await _raw_pass(engine)
        await _mark_done(engine, _RAW_FLAG)
    if not await _flag_done(engine, _ARCHIVE_FLAG):
        await _archive_pass(engine)
        await _mark_done(engine, _ARCHIVE_FLAG)
    if not await _flag_done(engine, _CAPTURE_FLAG):
        await _capture_metrics_pass(engine)
        await _mark_done(engine, _CAPTURE_FLAG)


async def _flag_done(engine, key: str) -> bool:
    from sqlalchemy import text

    async with engine.connect() as conn:
        return (await conn.execute(
            text("SELECT value FROM system_settings WHERE key = :k"), {"k": key},
        )).first() is not None


async def _mark_done(engine, key: str) -> None:
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO system_settings (key, value) VALUES (:k, 'done') ON CONFLICT (key) DO NOTHING"
        ), {"k": key})
    logger.info("historical rescore %s committed", key)


async def _json_pass(engine) -> None:
    """Collected-only percentage for JSON rows. Raw captures are left alone."""
    import json

    from sqlalchemy import text

    from services.shared.assessment.json_rescore import rescore_archived_row

    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            """SELECT id::text AS id, overall_health_score, parsed_metrics, health_checks,
                      input_kind, raw_sections
               FROM output_file_analyses
               WHERE status = 'completed'
                 AND coalesce(parsed_metrics->'assessment'->>'rescored_from', '') <> 'collector_archive'"""
        ))).mappings().all()
    done = 0
    for row in rows:
        planned = rescore_archived_row(dict(row))
        if not planned:
            continue
        async with engine.begin() as conn:
            await conn.execute(text(
                """UPDATE output_file_analyses
                   SET overall_health_score = :score, overall_status = :status,
                       parsed_metrics = CAST(:parsed AS JSONB)
                   WHERE id = :id"""
            ), {
                "id": row["id"],
                "score": planned["overall_health_score"],
                "status": planned["overall_status"],
                "parsed": json.dumps(planned["parsed_metrics"]),
            })
        done += 1
    logger.info("json collected rescore updated %s rows", done)


async def _raw_pass(engine) -> None:
    """Rulebook grades for captures whose command text is already stored.

    ``assess`` runs outside a transaction. A single large capture can take
    long enough that an open transaction around it would be closed by
    idle_in_transaction_session_timeout.
    """
    import json

    from sqlalchemy import text

    from services.shared.assessment import assess, to_analysis_result
    from services.shared.assessment.config import config_from_payload
    from services.shared.assessment.detect import has_command_capture

    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            """SELECT id::text AS id, raw_sections->>'collection' AS collection,
                      COALESCE(input_kind, 'collector_archive') AS input_kind
               FROM output_file_analyses
               WHERE status = 'completed' AND raw_sections ? 'collection'
                 AND coalesce(parsed_metrics->>'schema_version', '') <> 'rulebook-4.1'"""
        ))).mappings().all()
    config = config_from_payload({})
    done = 0
    for row in rows:
        collection = row["collection"] or ""
        if not has_command_capture(collection):
            continue
        kind = row["input_kind"] or "raw_command_output"
        result = to_analysis_result(assess(collection, config), input_kind=kind)
        async with engine.begin() as conn:
            await conn.execute(text(
                """UPDATE output_file_analyses
                   SET overall_health_score = :score, overall_status = :status,
                       parsed_metrics = CAST(:parsed AS JSONB),
                       health_checks = CAST(:checks AS JSONB)
                   WHERE id = :id"""
            ), {
                "id": row["id"],
                "score": result["overall_health_score"],
                "status": result["overall_status"],
                "parsed": json.dumps(result["parsed_metrics"]),
                "checks": json.dumps(result["health_checks"]),
            })
        done += 1
    logger.info("raw rulebook rescore updated %s rows", done)


async def _archive_pass(engine) -> None:
    """Re-read stored files whose analysis has no command text yet."""
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.services.rulebook_runner import regrade_stored_uploads

    async with AsyncSession(engine, expire_on_commit=False) as session:
        result = await regrade_stored_uploads(session, None, pending_only=True)
    logger.info("archive rescore %s", result)


async def _capture_metrics_pass(engine) -> None:
    """Fill the Performance-page metrics of raw captures graded before they existed.

    Only ``parsed_metrics.categories`` (and the ``capture_metrics`` marker) is
    rewritten. The stored score, status, health checks and alerts stay exactly
    as they were, so a deploy never moves a host's grade.
    """
    import json

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.services.rulebook_runner import load_config
    from services.shared.assessment import assess, to_analysis_result
    from services.shared.assessment.capture_metrics import (
        CAPTURE_METRICS_VERSION,
        apply_capture_policy,
        load_capture_policy,
    )
    from services.shared.assessment.detect import has_command_capture

    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            """SELECT id::text AS id, asset_id::text AS asset_id,
                      COALESCE(input_kind, 'raw_command_output') AS input_kind
               FROM output_file_analyses
               WHERE status = 'completed' AND raw_sections ? 'collection'
                 AND parsed_metrics->>'schema_version' = 'rulebook-4.1'
                 AND parsed_metrics->>'capture_metrics' IS NULL
               ORDER BY id"""
        ))).mappings().all()
    done = 0
    for row in rows:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            collection = (await session.execute(text(
                "SELECT raw_sections->>'collection' FROM output_file_analyses WHERE id = :id"
            ), {"id": row["id"]})).scalar_one_or_none() or ""
            config, _partner = await load_config(session, row["asset_id"])
            configured = await load_capture_policy(session, row["asset_id"])
            await session.commit()
        if not has_command_capture(collection):
            continue
        # Graded with no transaction open, like the other passes.
        result = to_analysis_result(assess(collection, config), input_kind=row["input_kind"])
        apply_capture_policy(result["parsed_metrics"], configured)
        async with engine.begin() as conn:
            await conn.execute(text(
                """UPDATE output_file_analyses
                   SET parsed_metrics = jsonb_set(
                       jsonb_set(parsed_metrics, '{categories}', CAST(:categories AS JSONB)),
                       '{capture_metrics}', to_jsonb(CAST(:version AS INTEGER)))
                   WHERE id = :id"""
            ), {
                "id": row["id"],
                "categories": json.dumps(result["parsed_metrics"]["categories"]),
                "version": CAPTURE_METRICS_VERSION,
            })
        done += 1
    logger.info("raw capture metrics backfill updated %s rows", done)


if __name__ == "__main__":
    url = owner_url()
    code = run([(url, schema, POLICIES)])
    if code == 0:
        import asyncio

        from sqlalchemy.ext.asyncio import create_async_engine

        async def _backfill():
            engine = create_async_engine(
                url, connect_args={"server_settings": {"app.rls_context": "system"}},
            )
            try:
                await backfill_historical_scores(engine)
            finally:
                await engine.dispose()

        asyncio.run(_backfill())
    sys.exit(code)
