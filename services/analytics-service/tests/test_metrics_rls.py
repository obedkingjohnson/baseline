"""Tenant isolation of the metrics database is enforced by PostgreSQL.

Plain SQL as the application role ``baseline_app`` (every application check
bypassed) still cannot read or write another tenant's metric rows.
"""
import asyncio
import os
import uuid
from datetime import datetime, timezone

import asyncpg
import pytest

from services.shared import testing

URL = os.environ["METRICS_DATABASE_URL"].replace("+asyncpg", "")
A, B = uuid.uuid4(), uuid.uuid4()
AA, AB = uuid.uuid4(), uuid.uuid4()
NOW = datetime.now(timezone.utc)


async def _conn(client=None, admin=False, system=False):
    c = await asyncpg.connect(URL)
    await c.execute("BEGIN")
    await c.execute(
        "SELECT set_config('app.current_client_id', $1, true),"
        " set_config('app.is_platform_admin', $2, true), set_config('app.rls_context', $3, true)",
        str(client) if client else "", "on" if admin else "off", "system" if system else "")
    return c


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module", autouse=True)
def seed():
    async def go():
        c = await _conn(system=True)
        for cid, aid in ((A, AA), (B, AB)):
            await c.execute("INSERT INTO metric_asset_tenants VALUES ($1,$2,now())", aid, cid)
            await c.execute("INSERT INTO metric_readings (time,asset_id,metric_name,value) VALUES ($1,$2,'cpu',1)", NOW, aid)
            await c.execute("INSERT INTO metric_baselines VALUES ($1,'cpu',1,0,1,1,1,5,14,now())", aid)
        await c.execute("COMMIT")
        await c.close()
    run(go())


def test_role_cannot_bypass_and_rls_forced():
    async def go():
        c = await asyncpg.connect(URL)
        r = await c.fetchrow("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        assert r["rolsuper"] is False and r["rolbypassrls"] is False
        for t in ("metric_readings", "metric_baselines", "metric_asset_tenants"):
            assert await c.fetchval("SELECT relforcerowsecurity FROM pg_class WHERE relname=$1", t) is True
            assert await c.fetchval("SELECT tableowner FROM pg_tables WHERE tablename=$1", t) != "baseline_app"
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await c.execute("ALTER TABLE metric_readings DISABLE ROW LEVEL SECURITY")
        await c.close()
    run(go())


def test_no_context_sees_nothing():
    async def go():
        c = await asyncpg.connect(URL)
        for t in ("metric_readings", "metric_baselines", "metric_asset_tenants"):
            assert await c.fetchval(f"SELECT count(*) FROM {t}") == 0
        await c.close()
    run(go())


def test_tenant_sees_only_own_metrics():
    async def go():
        c = await _conn(A)
        assets = {r["asset_id"] for r in await c.fetch("SELECT asset_id FROM metric_readings")}
        assert assets == {AA}
        assert await c.fetchval("SELECT count(*) FROM metric_baselines WHERE asset_id=$1", AB) == 0
        assert await c.fetchval("SELECT count(*) FROM metric_asset_tenants WHERE asset_id=$1", AB) == 0
        await c.close()
    run(go())


def test_tenant_cannot_write_or_change_other_tenant():
    async def go():
        c = await _conn(A)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await c.execute("INSERT INTO metric_readings (time,asset_id,metric_name,value) VALUES (now(),$1,'cpu',9)", AB)
        await c.execute("ROLLBACK")
        await c.execute("BEGIN")
        await c.execute("SELECT set_config('app.current_client_id', $1, true)", str(A))
        assert await c.execute("UPDATE metric_readings SET value=99 WHERE asset_id=$1", AB) == "UPDATE 0"
        assert await c.execute("DELETE FROM metric_baselines WHERE asset_id=$1", AB) == "DELETE 0"
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await c.execute("UPDATE metric_asset_tenants SET client_id=$1 WHERE asset_id=$2", B, AA)
        await c.execute("ROLLBACK")
        await c.close()
    run(go())


def test_unmapped_asset_rows_cannot_be_planted():
    async def go():
        c = await _conn(A)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await c.execute("INSERT INTO metric_asset_tenants VALUES ($1,$2,now())", uuid.uuid4(), B)
        await c.close()
    run(go())


def test_admin_and_system_see_all():
    async def go():
        for kw in ({"admin": True}, {"system": True}):
            c = await _conn(**kw)
            assert await c.fetchval("SELECT count(DISTINCT asset_id) FROM metric_readings WHERE asset_id = ANY($1)", [AA, AB]) == 2
            await c.close()
    run(go())


def test_api_trends_isolated(client):
    other = testing.token("READ_ONLY", str(B))
    r = client.get(f"/api/v1/health/assets/{AA}/baselines", headers=other)
    assert r.status_code in (403, 404)
