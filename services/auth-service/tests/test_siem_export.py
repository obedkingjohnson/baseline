"""Audit trail export to a SIEM: cursor, at-least-once retry, backfill, loop."""
import asyncio
import os

import pytest


class Target:
    def __init__(self, fail=False):
        self.fail, self.got = fail, []

    def send(self, events):
        if self.fail:
            raise RuntimeError("collector down")
        self.got.extend(events)
        return len(events)


async def _run(targets, *, reset=False, batch=500, backfill=False):
    import redis.asyncio as aioredis
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.services import siem_export
    from services.shared import rls, siem

    r = aioredis.from_url(os.environ["TEST_REDIS_URL"])
    if reset:
        await r.delete(siem_export.CURSOR_KEY)
    if backfill:
        os.environ["SIEM_BACKFILL"] = "true"
    engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    cfg = siem.SiemConfig(enabled=True, batch_size=batch)
    try:
        with rls.system_context():
            async with async_sessionmaker(engine)() as s:
                return await siem_export.export_once(s, r, cfg, targets)
    finally:
        os.environ.pop("SIEM_BACKFILL", None)
        await engine.dispose()
        await r.aclose()


def _fail_login(client, n=1):
    for i in range(n):
        client.post("/api/v1/auth/login", json={"email": f"nobody{i}@example.com", "password": "Wrong-password-1!"})


def test_first_run_starts_at_end_then_exports_new_events(client):
    _fail_login(client)
    t = Target()
    assert asyncio.run(_run([t], reset=True)) == 0 and t.got == []
    _fail_login(client, 2)
    assert asyncio.run(_run([t])) >= 2
    assert {e["action"] for e in t.got} >= {"login_failed"}
    assert asyncio.run(_run([t])) == 0  # cursor moved


def test_failed_delivery_keeps_cursor_and_retries(client):
    asyncio.run(_run([Target()]))
    _fail_login(client)
    with pytest.raises(RuntimeError):
        asyncio.run(_run([Target(fail=True)]))
    ok = Target()
    assert asyncio.run(_run([ok])) >= 1 and ok.got


def test_backfill_and_batching(client):
    _fail_login(client, 3)
    t = Target()
    assert asyncio.run(_run([t], reset=True, batch=2, backfill=True)) == 2
    assert asyncio.run(_run([t], batch=2)) == 2
    ids = [e["id"] for e in t.got]
    assert ids == sorted(ids) and len(set(ids)) == 4


def test_loop_disabled_returns_immediately(monkeypatch):
    from app.services import siem_export

    monkeypatch.delenv("SIEM_ENABLED", raising=False)
    assert asyncio.run(siem_export.export_loop()) is None


def test_loop_runs_and_survives_errors(monkeypatch):
    from app.services import siem_export

    monkeypatch.setenv("SIEM_ENABLED", "true")
    monkeypatch.setenv("SIEM_TRANSPORTS", "webhook")
    monkeypatch.setenv("SIEM_WEBHOOK_URL", "https://siem.invalid/in")
    monkeypatch.setenv("SIEM_WEBHOOK_SECRET", "k")
    monkeypatch.setenv("SIEM_INTERVAL_SECONDS", "0.01")
    calls = []

    async def fake_once(session, redis, cfg, targets=None):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        if len(calls) == 2:
            return cfg.batch_size
        raise asyncio.CancelledError

    monkeypatch.setattr(siem_export, "export_once", fake_once)

    async def go():
        with pytest.raises(asyncio.CancelledError):
            await siem_export.export_loop()
    asyncio.run(go())
    assert len(calls) == 3
