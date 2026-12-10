"""Live samples compress, and tenants stay isolated without RLS.

TimescaleDB refuses compression on a table with row-level security, so the
live hypertables have none. The application role reads them only through
the tenant-checked views and writes them only through the SECURITY DEFINER
functions. These tests run as ``baseline_app`` with plain SQL, so no
application check is involved.
"""
import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import asyncpg
import pytest

from services.shared import testing

URL = os.environ["METRICS_DATABASE_URL"].replace("+asyncpg", "")
A, B = uuid.uuid4(), uuid.uuid4()
AA, AB = uuid.uuid4(), uuid.uuid4()
NOW = datetime.now(timezone.utc)


def run(coro):
    return asyncio.run(coro)


async def _conn(client=None, admin=False, system=False):
    c = await asyncpg.connect(URL)
    await c.execute("BEGIN")
    await c.execute(
        "SELECT set_config('app.current_client_id', $1, true),"
        " set_config('app.is_platform_admin', $2, true), set_config('app.rls_context', $3, true)",
        str(client) if client else "", "on" if admin else "off", "system" if system else "")
    return c


def _rows(*values, metric="cpu.used_pct", when=None):
    import json
    moment = when or NOW - timedelta(minutes=1)
    return json.dumps([{"time": (moment - timedelta(seconds=i)).isoformat(), "metric": metric,
                        "series": "", "value": v, "unit": "%"} for i, v in enumerate(values)])


@pytest.fixture(scope="module", autouse=True)
def seed():
    for cid, aid in ((A, AA), (B, AB)):
        testing.owner_sql("INSERT INTO metric_asset_tenants (asset_id, client_id, updated_at) VALUES ($1, $2, now())",
                          aid, cid, db="baseline_metrics")
        testing.owner_sql("INSERT INTO live_samples (time, asset_id, metric, series_key, value, unit) "
                          "VALUES ($1, $2, 'cpu.used_pct', '', 10, '%')", NOW - timedelta(minutes=2), aid,
                          db="baseline_metrics")
        testing.owner_sql("INSERT INTO live_processes (time, asset_id, pid, name, cpu_pct, mem_pct, rss_bytes) "
                          "VALUES ($1, $2, 1, 'init', 0.1, 0.1, 10)", NOW - timedelta(minutes=2), aid,
                          db="baseline_metrics")


def _one(sql, *args):
    rows = testing.owner_sql(sql, *args, db="baseline_metrics", fetch=True)
    return rows[0][0] if rows else None


def test_live_tables_have_no_rls_and_a_compression_policy():
    for table in ("live_samples", "live_processes"):
        assert _one("SELECT relrowsecurity FROM pg_class WHERE relname = $1", table) is False
        assert _one("SELECT count(*) FROM pg_policies WHERE tablename = $1", table) == 0
        assert _one("SELECT compression_enabled FROM timescaledb_information.hypertables "
                    "WHERE hypertable_name = $1", table) is True
        assert _one("SELECT count(*) FROM timescaledb_information.jobs "
                    "WHERE proc_name = 'policy_compression' AND hypertable_name = $1", table) == 1
    segment = _one("SELECT string_agg(attname, ',' ORDER BY segmentby_column_index) "
                   "FROM timescaledb_information.compression_settings "
                   "WHERE hypertable_name = 'live_samples' AND segmentby_column_index IS NOT NULL")
    assert segment == "asset_id,metric,series_key"


def test_an_old_chunk_compresses_and_stays_readable_through_the_view():
    old = NOW - timedelta(days=3)
    testing.owner_sql("INSERT INTO live_samples (time, asset_id, metric, series_key, value, unit) "
                      "VALUES ($1, $2, 'mem.used_pct', '', 42, '%')", old, AA, db="baseline_metrics")
    testing.owner_sql("SELECT compress_chunk(c, if_not_compressed => true) "
                      "FROM show_chunks('live_samples', older_than => INTERVAL '2 days') c",
                      db="baseline_metrics")
    assert _one("SELECT count(*) FROM timescaledb_information.chunks "
                "WHERE hypertable_name = 'live_samples' AND is_compressed") >= 1

    async def go():
        c = await _conn(A)
        value = await c.fetchval("SELECT value FROM live_samples_v WHERE asset_id = $1 AND metric = 'mem.used_pct'", AA)
        await c.close()
        return value
    assert run(go()) == 42

    # A later deploy re-runs the lockdown. ALTER TABLE on a hypertable with a
    # compressed chunk fails, so this used to abort and leave the grants open.
    from app.migrate import lock_down_metrics
    run(lock_down_metrics(os.environ["MIGRATION_METRICS_DATABASE_URL"]))
    assert _one("SELECT has_table_privilege('baseline_app', 'live_samples', 'SELECT')") is False
    assert _one("SELECT has_table_privilege('baseline_app', 'live_samples_v', 'SELECT')") is True
    assert _one("SELECT count(*) FROM timescaledb_information.jobs "
                "WHERE proc_name = 'policy_compression' AND hypertable_name = 'live_samples'") == 1


def test_app_role_has_no_direct_access_to_live_tables():
    async def go():
        c = await asyncpg.connect(URL)
        for sql in ("SELECT count(*) FROM live_samples", "SELECT count(*) FROM live_processes",
                    "SELECT count(*) FROM live_samples_5m", "SELECT count(*) FROM live_samples_1h"):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c.fetchval(sql)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await c.execute("INSERT INTO live_samples (time, asset_id, metric, series_key, value) "
                            "VALUES (now(), $1, 'cpu.used_pct', '', 1)", AA)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await c.execute("ALTER TABLE live_samples ENABLE ROW LEVEL SECURITY")
        await c.close()
    run(go())


def test_tenant_reads_only_its_own_samples_and_processes():
    async def go():
        c = await _conn(A)
        samples = {r["asset_id"] for r in await c.fetch(
            "SELECT DISTINCT asset_id FROM live_samples_v WHERE asset_id = ANY($1)", [AA, AB])}
        processes = {r["asset_id"] for r in await c.fetch(
            "SELECT DISTINCT asset_id FROM live_processes_v WHERE asset_id = ANY($1)", [AA, AB])}
        await c.close()
        none = await _conn()
        hidden = await none.fetchval("SELECT count(*) FROM live_samples_v WHERE asset_id = ANY($1)", [AA, AB])
        await none.close()
        return samples, processes, hidden
    samples, processes, hidden = run(go())
    assert samples == {AA}
    assert processes == {AA}
    assert hidden == 0


def test_admin_and_system_read_every_tenant():
    async def go():
        seen = []
        for kw in ({"admin": True}, {"system": True}):
            c = await _conn(**kw)
            seen.append(await c.fetchval(
                "SELECT count(DISTINCT asset_id) FROM live_samples_v WHERE asset_id = ANY($1)", [AA, AB]))
            await c.close()
        return seen
    assert run(go()) == [2, 2]


def test_tenant_writes_its_own_asset_but_not_another_tenants():
    async def go():
        c = await _conn(A)
        written = await c.fetchval("SELECT public.baseline_write_live_samples($1, $2::jsonb)", AA, _rows(1.0, 2.0))
        procs = await c.fetchval(
            "SELECT public.baseline_write_live_processes($1, $2::jsonb)", AA,
            '[{"time": "%s", "pid": 7, "name": "sshd", "cpu": 1.5, "mem": 0.2, "rss": 100}]' % NOW.isoformat())
        await c.execute("COMMIT")
        await c.close()
        refused = []
        for target, procedure in ((AB, "baseline_write_live_samples"), (AB, "baseline_write_live_processes"),
                                  (uuid.uuid4(), "baseline_write_live_samples")):
            c = await _conn(A)
            try:
                await c.fetchval(f"SELECT public.{procedure}($1, $2::jsonb)", target, _rows(99.0))
            except asyncpg.InsufficientPrivilegeError:
                refused.append(True)
            finally:
                await c.close()
        return written, procs, refused
    written, procs, refused = run(go())
    assert written == 2 and procs == 1
    assert refused == [True, True, True]
    assert _one("SELECT count(*) FROM live_samples WHERE asset_id = $1 AND value = 99", AB) == 0


def test_system_write_upserts_and_no_context_write_is_refused():
    async def go():
        c = await _conn(system=True)
        first = await c.fetchval("SELECT public.baseline_write_live_samples($1, $2::jsonb)", AB, _rows(5.0, metric="swap.used_pct"))
        again = await c.fetchval("SELECT public.baseline_write_live_samples($1, $2::jsonb)", AB, _rows(6.0, metric="swap.used_pct"))
        await c.execute("COMMIT")
        await c.close()
        blank = await _conn()
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await blank.fetchval("SELECT public.baseline_write_live_samples($1, $2::jsonb)", AB, _rows(7.0))
        await blank.close()
        return first, again
    assert run(go()) == (1, 1)
    assert _one("SELECT value FROM live_samples WHERE asset_id = $1 AND metric = 'swap.used_pct'", AB) == 6.0


def test_tenant_api_cannot_read_another_tenants_live_series(client):
    other = testing.token("READ_ONLY", str(B))
    response = client.get(f"/api/v1/live/assets/{AA}?preset=15m&metric=cpu.used_pct", headers=other)
    assert response.status_code in (403, 404)
    own = client.get(f"/api/v1/live/assets/{AB}?preset=15m&metric=cpu.used_pct", headers=other)
    if own.status_code == 200:
        assert all(point["value"] != 1.0 for point in own.json()["series"].get("cpu.used_pct", {}).get("", []))


def test_rows_json_drops_values_json_cannot_carry():
    import json
    from services.shared.live_schema import rows_json
    out = json.loads(rows_json([{"time": NOW, "value": float("nan")}, {"time": NOW, "value": 1.5}]))
    assert out == [{"time": NOW.isoformat(), "value": 1.5}]


def test_remote_write_refuses_unknown_and_malformed_assets(client, monkeypatch):
    monkeypatch.setenv("REMOTE_WRITE_TOKEN", "rw-test")
    headers = {"Authorization": "Bearer rw-test"}
    missing = client.post("/api/v1/live/write", headers={**headers, "X-Asset-Id": str(uuid.uuid4())}, content=b"")
    assert missing.status_code == 404, missing.text
    malformed = client.post("/api/v1/live/write", headers={**headers, "X-Asset-Id": "not-a-uuid"}, content=b"")
    assert malformed.status_code == 422, malformed.text


def test_otlp_maps_a_new_asset_then_writes_through_the_function(client, monkeypatch):
    import json
    monkeypatch.setenv("REMOTE_WRITE_TOKEN", "rw-test")
    cid, aid = uuid.uuid4(), uuid.uuid4()
    testing.owner_sql("INSERT INTO clients (id, name, is_active, created_at, updated_at) VALUES ($1, $2, true, now(), now())",
                      cid, "OTLP " + cid.hex[:6])
    testing.owner_sql("INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at) "
                      "VALUES ($1, $2, 'otlp-01', 'UNKNOWN', now(), now())", aid, cid)
    assert _one("SELECT count(*) FROM metric_asset_tenants WHERE asset_id = $1", aid) == 0
    body = json.dumps({"resourceMetrics": [{"scopeMetrics": [{"metrics": [{
        "name": "cpu.used_pct",
        "gauge": {"dataPoints": [{"asDouble": 7.5, "timeUnixNano": int((NOW - timedelta(seconds=30)).timestamp() * 1e9)}]},
    }]}]}]}).encode()
    stored = client.post("/api/v1/live/otlp/v1/metrics",
                         headers={"Authorization": "Bearer rw-test", "X-Asset-Id": str(aid)}, content=body)
    assert stored.status_code == 200, stored.text
    assert stored.json()["stored"] == 1
    assert _one("SELECT client_id FROM metric_asset_tenants WHERE asset_id = $1", aid) == cid
    assert _one("SELECT value FROM live_samples WHERE asset_id = $1", aid) == 7.5
    own = client.get(f"/api/v1/live/assets/{aid}?preset=15m&metric=cpu.used_pct",
                     headers=testing.token("READ_ONLY", str(cid)))
    assert own.status_code == 200, own.text
    assert own.json()["series"]["cpu.used_pct"][""][0]["value"] == 7.5
