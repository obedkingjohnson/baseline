"""Row-level security is enforced by PostgreSQL itself.

These tests talk to the database as the application role ``baseline_app`` with
plain SQL, i.e. with every application-layer check bypassed, and show that
cross-tenant reads and writes still fail.
"""
import asyncio
import os
import uuid

import asyncpg
import pytest

APP_URL = os.environ["DATABASE_URL"].replace("+asyncpg", "")
A, B = str(uuid.uuid4()), str(uuid.uuid4())


async def _conn(client=None, admin=False, system=False):
    c = await asyncpg.connect(APP_URL)
    await c.execute("BEGIN")
    await c.execute(
        "SELECT set_config('app.current_client_id', $1, true),"
        " set_config('app.is_platform_admin', $2, true), set_config('app.rls_context', $3, true)",
        client or "", "on" if admin else "off", "system" if system else "")
    return c


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module", autouse=True)
def seed():
    async def go():
        c = await _conn(system=True)
        for cid in (A, B):
            await c.execute("INSERT INTO clients (id, name, is_active, created_at, updated_at)"
                            " VALUES ($1, $2, true, now(), now())", uuid.UUID(cid), f"client-{cid[:4]}")
            await c.execute(
                "INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at)"
                " VALUES ($1, $2, $3, 'ONLINE', now(), now())",
                uuid.uuid4(), uuid.UUID(cid), f"host-{cid[:4]}")
        await c.execute("COMMIT")
        await c.close()
    run(go())


def test_app_role_is_not_owner_and_cannot_bypass():
    async def go():
        c = await asyncpg.connect(APP_URL)
        row = await c.fetchrow("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        assert row["rolsuper"] is False and row["rolbypassrls"] is False
        owner = await c.fetchval("SELECT tableowner FROM pg_tables WHERE tablename = 'assets'")
        assert owner != "baseline_app"
        forced = await c.fetchval("SELECT relforcerowsecurity FROM pg_class WHERE relname = 'assets'")
        assert forced is True
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await c.execute("ALTER TABLE assets DISABLE ROW LEVEL SECURITY")
        await c.close()
    run(go())


def test_no_context_sees_nothing():
    async def go():
        c = await asyncpg.connect(APP_URL)  # no settings at all
        assert await c.fetchval("SELECT count(*) FROM assets") == 0
        assert await c.fetchval("SELECT count(*) FROM clients") == 0
        await c.close()
    run(go())


def test_tenant_reads_only_own_rows():
    async def go():
        c = await _conn(A)
        hosts = [r["tenant_id"] for r in await c.fetch("SELECT tenant_id FROM assets")]
        assert hosts and all(str(h) == A for h in hosts)
        assert await c.fetchval("SELECT count(*) FROM assets WHERE tenant_id = $1", uuid.UUID(B)) == 0
        assert await c.fetchval("SELECT count(*) FROM clients WHERE id = $1", uuid.UUID(B)) == 0
        await c.close()
    run(go())


def test_tenant_cannot_write_other_tenant():
    async def go():
        c = await _conn(A)
        assert await c.execute("UPDATE assets SET hostname = 'pwned' WHERE tenant_id = $1",
                               uuid.UUID(B)) == "UPDATE 0"
        assert await c.execute("DELETE FROM clients WHERE id = $1", uuid.UUID(B)) == "DELETE 0"
        with pytest.raises(asyncpg.InsufficientPrivilegeError):  # WITH CHECK violation
            await c.execute(
                "INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at)"
                " VALUES ($1, $2, 'x', 'ONLINE', now(), now())", uuid.uuid4(), uuid.UUID(B))
        await c.execute("ROLLBACK")
        c2 = await _conn(A)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):  # cannot move a row out
            await c2.execute("UPDATE assets SET tenant_id = $1 WHERE tenant_id = $2",
                             uuid.UUID(B), uuid.UUID(A))
        await c2.close()
        await c.close()
    run(go())


def test_platform_admin_bypass_sees_all():
    async def go():
        c = await _conn(admin=True)
        assert await c.fetchval("SELECT count(DISTINCT tenant_id) FROM assets") >= 2
        await c.close()
    run(go())


def test_settings_are_transaction_local():
    async def go():
        c = await _conn(admin=True)
        await c.execute("COMMIT")
        assert await c.fetchval("SELECT count(*) FROM assets") == 0
        await c.close()
    run(go())


def test_api_cross_tenant_blocked_even_if_app_check_skipped(client, monkeypatch):
    """Disable the app-layer tenant filter; the database still blocks B's data."""
    from services.shared import testing
    import app.routers.assets as assets_router

    if hasattr(assets_router, "effective_client_filter"):
        monkeypatch.setattr(assets_router, "effective_client_filter", lambda user, requested: requested)
    r = client.get("/api/v1/assets/", headers=testing.token("CLIENT_ADMIN", A), params={"tenant_id": B})
    assert r.status_code == 200
    body = r.json()
    items = body.get("items", body) if isinstance(body, dict) else body
    assert all(str(i.get("tenant_id")) == A for i in items)
