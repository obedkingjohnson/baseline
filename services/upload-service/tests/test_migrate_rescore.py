"""Historical rescores must finish under Postgres's idle-in-transaction limit.

``idle_in_transaction_session_timeout`` is 10 minutes. The archive pass used
to read stored files on a second connection while the migration transaction
still held ACCESS EXCLUSIVE on ``output_file_analyses`` (from ADD COLUMN) and
the shared metadata advisory lock. The file read blocked, Postgres closed the
idle transaction, and the completion flag never committed, so every later
``make up`` repeated the failure. analytics-migrate waits on that same
advisory lock, so it sat for the same 10 minutes and then exited 0.
"""
import asyncio
import json
import threading
import time
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from services.shared import testing

RAW = (
    b"##### [C13]\nFilesystem 512-blocks Used Available Capacity Mounted on\n"
    b"/dev/hd4 1048576 20000 1000000 2% /\n"
)
FLAGS = (
    "json_collected_rescore_v1",
    "raw_rulebook_rescore_v1",
    "archive_raw_rescore_v1",
    "raw_capture_metrics_v1",
)


def run(coro):
    return asyncio.run(coro)


def _sync_fetch(sql, *args):
    """asyncpg from a thread so a probe can run while the test loop is blocked."""
    import os

    import asyncpg

    url = os.environ["MIGRATION_DATABASE_URL"].replace("+asyncpg", "")

    def _go():
        async def inner():
            conn = await asyncpg.connect(url)
            try:
                return await conn.fetch(sql, *args)
            finally:
                await conn.close()

        return asyncio.run(inner())

    box = []

    def _target():
        box.append(_go())

    thread = threading.Thread(target=_target)
    thread.start()
    thread.join()
    return box[0]


def _flag(key):
    rows = testing.owner_sql(
        "SELECT value FROM system_settings WHERE key = $1", key, fetch=True,
    )
    return rows[0]["value"] if rows else None


def _clear():
    testing.owner_sql("DELETE FROM system_settings WHERE key = ANY($1::text[])", list(FLAGS))


def test_historical_rescore_survives_idle_timeout_and_can_resume(monkeypatch, tmp_path):
    """DDL commits before the backfill, and a killed run continues from the rows already saved."""
    _clear()
    engine = create_async_engine(
        __import__("os").environ["MIGRATION_DATABASE_URL"],
        connect_args={"server_settings": {
            # Production uses 10min. A sub-second limit makes the old "hold the
            # DDL transaction while another connection reads the file" bug fail here.
            "idle_in_transaction_session_timeout": "500",
            "application_name": "upload-rescore-test",
        }},
    )
    first = tmp_path / "one.txt"
    second = tmp_path / "two.txt"
    first.write_bytes(RAW)
    second.write_bytes(RAW)
    calls = {"n": 0, "exclusive": None, "idle": None, "lock_free": None}
    ids = []

    def fake_read(path, download=None):
        calls["n"] += 1
        if calls["n"] == 1:
            locks = _sync_fetch(
                """SELECT count(*) AS n FROM pg_locks l
                   JOIN pg_class c ON c.oid = l.relation
                   WHERE c.relname = 'output_file_analyses' AND l.mode = 'AccessExclusiveLock'"""
            )
            idle = _sync_fetch(
                """SELECT count(*) AS n FROM pg_stat_activity
                   WHERE application_name = 'upload-rescore-test' AND state = 'idle in transaction'"""
            )
            locked = _sync_fetch("SELECT pg_try_advisory_lock(724001) AS ok")
            calls["exclusive"] = locks[0]["n"]
            calls["idle"] = idle[0]["n"]
            calls["lock_free"] = locked[0]["ok"]
            if locked[0]["ok"]:
                _sync_fetch("SELECT pg_advisory_unlock(724001)")
            time.sleep(1.2)
            return RAW
        raise RuntimeError("stop after the first stored file")

    from services.shared.assessment import stored_capture

    monkeypatch.setattr(stored_capture, "read_stored_upload", fake_read)

    async def _value(key):
        async with engine.connect() as conn:
            row = (await conn.execute(
                text("SELECT value FROM system_settings WHERE key = :k"), {"k": key},
            )).first()
            return row[0] if row else None

    async def go():
        import app.migrate as migrate

        ids.extend(await _insert_archives(engine, [str(first), str(second)]))
        await migrate.schema(engine)
        # The flag is written only after the backfill, outside schema(), so the
        # shared advisory lock (held for schema) is not held while files are read.
        assert await _value("archive_raw_rescore_v1") is None
        from app.migrate import backfill_historical_scores

        try:
            await backfill_historical_scores(engine)
        except RuntimeError as exc:
            assert "stop after the first stored file" in str(exc)
        else:
            raise AssertionError("the interrupted backfill should surface the read failure")
        assert await _value("json_collected_rescore_v1") == "done"
        assert await _value("raw_rulebook_rescore_v1") == "done"
        assert await _value("archive_raw_rescore_v1") is None
        await engine.dispose()

    try:
        run(go())
        assert calls["exclusive"] == 0
        assert calls["idle"] == 0
        assert calls["lock_free"] is True
        saved = testing.owner_sql(
            """SELECT count(*) AS n FROM output_file_analyses
               WHERE id = ANY($1::uuid[])
                 AND position('##### [' in coalesce(raw_sections->>'collection', '')) > 0""",
            ids, fetch=True,
        )
        assert saved[0]["n"] == 1

        def resume_read(path, download=None):
            calls["n"] += 1
            return RAW

        monkeypatch.setattr(stored_capture, "read_stored_upload", resume_read)
        before = calls["n"]

        async def finish():
            from app.migrate import backfill_historical_scores

            again = create_async_engine(
                __import__("os").environ["MIGRATION_DATABASE_URL"],
                connect_args={"server_settings": {
                    "idle_in_transaction_session_timeout": "500",
                    "application_name": "upload-rescore-test",
                }},
            )
            try:
                await backfill_historical_scores(again)
            finally:
                await again.dispose()

        run(finish())
        assert calls["n"] == before + 1
        assert _flag("archive_raw_rescore_v1") == "done"
        done = testing.owner_sql(
            """SELECT count(*) AS n FROM output_file_analyses
               WHERE id = ANY($1::uuid[])
                 AND position('##### [' in coalesce(raw_sections->>'collection', '')) > 0""",
            ids, fetch=True,
        )
        assert done[0]["n"] == 2

        calls["n"] = 0

        async def third():
            from app.migrate import backfill_historical_scores

            again = create_async_engine(__import__("os").environ["MIGRATION_DATABASE_URL"])
            try:
                await backfill_historical_scores(again)
            finally:
                await again.dispose()

        run(third())
        assert calls["n"] == 0
    finally:
        testing.owner_sql("DELETE FROM output_file_analyses WHERE id = ANY($1::uuid[])", ids)
        testing.owner_sql(
            "DELETE FROM upload_records WHERE id IN (SELECT upload_id FROM output_file_analyses WHERE id = ANY($1::uuid[]))",
            ids,
        )
        # Analyses are already gone; delete uploads by the paths we wrote.
        testing.owner_sql(
            "DELETE FROM upload_records WHERE minio_path = ANY($1::text[])",
            [str(first), str(second)],
        )
        _clear()


def test_json_and_raw_passes_commit_their_own_flags():
    _clear()
    engine = create_async_engine(__import__("os").environ["MIGRATION_DATABASE_URL"])
    json_id = uuid.uuid4()
    raw_id = uuid.uuid4()
    upload_ids = [uuid.uuid4(), uuid.uuid4()]

    async def seed():
        from app.models.output_file import OutputFileAnalysis
        from app.models.upload import UploadRecord, UploadStatus

        async with AsyncSession(engine, expire_on_commit=False) as session:
            session.add(UploadRecord(
                id=upload_ids[0], filename="j.json", original_name="host-20260101T000000Z.json",
                file_size=1, checksum="a" * 32, content_type="application/json",
                status=UploadStatus.COMPLETED, minio_path="", metadata_json={},
            ))
            session.add(UploadRecord(
                id=upload_ids[1], filename="c.txt", original_name="capture.txt",
                file_size=1, checksum="b" * 32, content_type="text/plain",
                status=UploadStatus.COMPLETED, minio_path="", metadata_json={},
            ))
            await session.flush()
            session.add(OutputFileAnalysis(
                id=json_id, upload_id=upload_ids[0], os_type="", parser_used="",
                parsed_metrics={"hostname": "kept"}, overall_health_score=69,
                overall_status="warning", health_checks=[{"status": "healthy"}, {"status": "critical"}],
                raw_sections={"summary": "{}"}, status="completed", error_message="",
                input_kind="collector_archive",
            ))
            session.add(OutputFileAnalysis(
                id=raw_id, upload_id=upload_ids[1], os_type="", parser_used="",
                parsed_metrics={"hostname": "raw"}, overall_health_score=1,
                overall_status="unknown", health_checks=[],
                raw_sections={"collection": RAW.decode()}, status="completed", error_message="",
                input_kind="raw_command_output",
            ))
            await session.commit()
        from app.migrate import backfill_historical_scores

        await backfill_historical_scores(engine)
        await engine.dispose()

    try:
        run(seed())
        row = testing.owner_sql(
            "SELECT overall_health_score, parsed_metrics FROM output_file_analyses WHERE id = $1",
            json_id, fetch=True,
        )[0]
        parsed = row["parsed_metrics"]
        if isinstance(parsed, str):
            parsed = json.loads(parsed)
        assert row["overall_health_score"] == 50
        assert parsed["hostname"] == "kept"
        assert parsed["collector_score"] == 69
        assert parsed["assessment"]["rescored_from"] == "collector_archive"
        raw = testing.owner_sql(
            "SELECT parsed_metrics->>'schema_version' AS version FROM output_file_analyses WHERE id = $1",
            raw_id, fetch=True,
        )[0]
        assert raw["version"] == "rulebook-4.1"
        assert _flag("json_collected_rescore_v1") == "done"
        assert _flag("raw_rulebook_rescore_v1") == "done"
        assert _flag("archive_raw_rescore_v1") == "done"

        async def again():
            from app.migrate import backfill_historical_scores

            other = create_async_engine(__import__("os").environ["MIGRATION_DATABASE_URL"])
            try:
                await backfill_historical_scores(other)
            finally:
                await other.dispose()

        run(again())
        assert _flag("json_collected_rescore_v1") == "done"
    finally:
        testing.owner_sql("DELETE FROM output_file_analyses WHERE id = ANY($1::uuid[])", [json_id, raw_id])
        testing.owner_sql("DELETE FROM upload_records WHERE id = ANY($1::uuid[])", upload_ids)
        _clear()


def test_capture_metrics_pass_fills_categories_and_keeps_the_score():
    """A raw capture graded before named metrics existed gets them on the next migrate."""
    from pathlib import Path

    _clear()
    for key in FLAGS[:3]:
        testing.owner_sql(
            "INSERT INTO system_settings (key, value) VALUES ($1, 'done') ON CONFLICT (key) DO NOTHING", key,
        )
    capture = (
        Path(__file__).resolve().parents[2]
        / "shared/assessment/tests/fixtures/appendix_a_terminal_paste_labhost.txt"
    ).read_text()
    engine = create_async_engine(__import__("os").environ["MIGRATION_DATABASE_URL"])
    analysis_id = uuid.uuid4()
    upload_id = uuid.uuid4()
    old = {
        "schema_version": "rulebook-4.1",
        "hostname": "labhost",
        "categories": {"memory": {"status": "low", "metrics": {"MEM-01:max ratio": {"value": 40, "unit": ""}}}},
    }
    checks = [{"check_name": "OS-08", "status": "critical"}]

    async def seed():
        from app.models.output_file import OutputFileAnalysis
        from app.models.upload import UploadRecord, UploadStatus

        async with AsyncSession(engine, expire_on_commit=False) as session:
            session.add(UploadRecord(
                id=upload_id, filename="l.txt", original_name="labhost_output",
                file_size=1, checksum="c" * 32, content_type="text/plain",
                status=UploadStatus.COMPLETED, minio_path="", metadata_json={},
            ))
            await session.flush()
            session.add(OutputFileAnalysis(
                id=analysis_id, upload_id=upload_id, os_type="AIX", parser_used="rulebook_v4.1",
                parsed_metrics=old, overall_health_score=82, overall_status="critical",
                health_checks=checks, raw_sections={"collection": capture}, status="completed",
                error_message="", input_kind="raw_command_output",
            ))
            await session.commit()
        from app.migrate import backfill_historical_scores

        await backfill_historical_scores(engine)
        await engine.dispose()

    try:
        run(seed())
        row = testing.owner_sql(
            "SELECT overall_health_score, overall_status, health_checks, parsed_metrics"
            " FROM output_file_analyses WHERE id = $1",
            analysis_id, fetch=True,
        )[0]
        parsed = row["parsed_metrics"]
        if isinstance(parsed, str):
            parsed = json.loads(parsed)
        stored_checks = row["health_checks"]
        if isinstance(stored_checks, str):
            stored_checks = json.loads(stored_checks)
        assert row["overall_health_score"] == 82
        assert row["overall_status"] == "critical"
        assert stored_checks == checks
        assert parsed["hostname"] == "labhost"
        assert parsed["capture_metrics"] == 1
        cpu = parsed["categories"]["cpu_processor"]["metrics"]
        assert cpu["idle_percent"]["unit"] == "%"
        assert cpu["load_average_1m"]["value"] == 3
        assert "MEM-01:max ratio" not in parsed["categories"]["memory"]["metrics"]
        assert _flag("raw_capture_metrics_v1") == "done"
    finally:
        testing.owner_sql("DELETE FROM output_file_analyses WHERE id = $1", analysis_id)
        testing.owner_sql("DELETE FROM upload_records WHERE id = $1", upload_id)
        _clear()


async def _insert_archives(engine, paths):
    from app.models.output_file import OutputFileAnalysis
    from app.models.upload import UploadRecord, UploadStatus

    ids = []
    async with AsyncSession(engine, expire_on_commit=False) as session:
        seeded = []
        for path in paths:
            upload_id = uuid.uuid4()
            analysis_id = uuid.uuid4()
            ids.append(analysis_id)
            seeded.append((analysis_id, upload_id))
            session.add(UploadRecord(
                id=upload_id, filename="f", original_name="00AABBCCDDEE-20261120T120000Z",
                file_size=len(RAW), checksum=uuid.uuid4().hex[:32], content_type="text/plain",
                status=UploadStatus.COMPLETED, minio_path=path, metadata_json={},
            ))
        await session.flush()
        for analysis_id, upload_id in seeded:
            session.add(OutputFileAnalysis(
                id=analysis_id, upload_id=upload_id, os_type="", parser_used="",
                parsed_metrics={"hostname": "old"}, overall_health_score=10,
                overall_status="unknown", health_checks=[], raw_sections={"summary": "{}"},
                status="completed", error_message="", input_kind="collector_archive",
            ))
        await session.commit()
    return ids
