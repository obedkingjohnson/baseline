"""High-rate ingestion: batched writes, Redis queue with back-pressure, drainer retry."""
import asyncio
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from services.shared import testing

I = testing.internal()


@pytest.fixture(scope="module")
def asset():
    cid, aid = uuid.uuid4(), uuid.uuid4()
    testing.owner_sql("INSERT INTO clients (id,name,is_active,created_at,updated_at) VALUES ($1,'Q',true,now(),now())", cid)
    testing.owner_sql("INSERT INTO assets (id,tenant_id,hostname,status,created_at,updated_at) VALUES ($1,$2,'q1','ONLINE',now(),now())", aid, cid)
    return str(cid), str(aid)


def _count(aid):
    return testing.owner_sql("SELECT count(*) FROM metric_readings WHERE asset_id=$1", uuid.UUID(aid),
                             db="baseline_metrics", fetch=True)[0][0]


def test_queue_mode_is_written_by_the_drainer(client, asset):
    cid, aid = asset
    now = datetime.now(timezone.utc)
    rows = [{"metric_name": "cpu.q", "value": float(i), "time": (now - timedelta(seconds=i)).isoformat()} for i in range(2500)]
    r = client.post("/api/v1/health/internal/readings", headers=I, params={"mode": "queue"},
                    json={"asset_id": aid, "readings": rows})
    assert r.status_code == 202 and r.json()["queued"] == 2500
    assert client.post("/api/v1/health/internal/readings", headers=I, params={"mode": "bogus"},
                       json={"asset_id": aid, "readings": rows[:1]}).status_code == 422
    deadline = time.time() + 20
    while _count(aid) < 2500 and time.time() < deadline:
        time.sleep(0.2)
    assert _count(aid) == 2500
    owner = testing.owner_sql("SELECT client_id FROM metric_asset_tenants WHERE asset_id=$1", uuid.UUID(aid),
                              db="baseline_metrics", fetch=True)[0][0]
    assert str(owner) == cid
    ro = testing.token("READ_ONLY", cid)
    assert client.get(f"/api/v1/health/assets/{aid}/anomalies", headers=ro).status_code == 200


def test_queue_full_gives_503(client, asset, monkeypatch):
    from app.services import ingest

    monkeypatch.setattr(ingest, "MAX_QUEUE", 0)
    r = client.post("/api/v1/health/internal/readings", headers=I, params={"mode": "queue"},
                    json={"asset_id": asset[1], "readings": [{"metric_name": "x", "value": 1, "time": "2026-01-01T00:00:00Z"}]})
    assert r.status_code == 503 and r.headers["retry-after"] == "5"


class FakeRedis:
    def __init__(self):
        self.q = []

    async def llen(self, k):
        return len(self.q)

    async def rpush(self, k, *v):
        self.q.extend(v); return len(self.q)

    async def lpush(self, k, *v):
        for x in v:
            self.q.insert(0, x)
        return len(self.q)

    async def lpop(self, k, n):
        out, self.q = self.q[:n], self.q[n:]
        return out or None


def test_drain_failure_puts_messages_back_in_order():
    from app.services import ingest

    r = FakeRedis()
    aid = uuid.uuid4()

    async def go():
        await ingest.enqueue(r, aid, [{"time": datetime(2026, 1, 1, tzinfo=timezone.utc), "metric_name": "a", "value": 1}])
        await ingest.enqueue(r, aid, [{"time": "2026-01-01T00:00:01+00:00", "metric_name": "b", "value": 2, "unit": "%"}])
        before = list(r.q)

        def broken():
            raise RuntimeError("db down")
        with pytest.raises(RuntimeError):
            await ingest.drain_once(r, broken, broken)
        assert r.q == before
        assert await ingest.drain_once(FakeRedis(), broken, broken) == 0
        assert json.loads(before[1])["readings"][0]["u"] == "%"
    asyncio.run(go())


def test_drain_loop_survives_errors(monkeypatch):
    from app.services import ingest

    calls = []

    async def fake(*a):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("x")
        if len(calls) == 2:
            return 5
        raise asyncio.CancelledError

    monkeypatch.setattr(ingest, "drain_once", fake)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda s: real_sleep(0))

    async def go():
        with pytest.raises(asyncio.CancelledError):
            await ingest.drain_loop(None, None, None)
    asyncio.run(go())
    assert len(calls) == 3


def test_chunks():
    from app.services.ingest import chunks

    assert [len(c) for c in chunks(list(range(2500)), 1000)] == [1000, 1000, 500]
