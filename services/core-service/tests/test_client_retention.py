"""Client data retention: deactivate, restore, read-only and access block."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import redis as redis_sync

from services.shared import client_retention, testing

PA = testing.token("PLATFORM_ADMIN")


def _redis():
    import os

    return redis_sync.from_url(os.environ["TEST_REDIS_URL"], decode_responses=True)


def _new_client(client, name=None):
    r = client.post("/api/v1/clients/", headers=PA, json={"name": name or "Ret " + uuid.uuid4().hex[:8]})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_retention_period_is_sixty_days():
    assert client_retention.RETENTION_DAYS == 60
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert client_retention.purge_after(start) == start + timedelta(days=60)


def test_only_platform_admin_can_deactivate_or_restore(client):
    cid = _new_client(client)
    ca = testing.token("CLIENT_ADMIN", cid)
    assert client.post(f"/api/v1/clients/{cid}/deactivate", headers=ca).status_code == 403
    assert client.delete(f"/api/v1/clients/{cid}", headers=ca).status_code == 403
    assert client.post(f"/api/v1/clients/{cid}/restore", headers=ca).status_code == 403
    assert client.post(f"/api/v1/clients/{uuid.uuid4()}/deactivate", headers=PA).status_code == 404


def test_deactivate_sets_dates_revokes_tokens_and_blocks_access(client):
    cid = _new_client(client)
    ca = testing.token("CLIENT_ADMIN", cid)
    assert client.get(f"/api/v1/clients/{cid}", headers=ca).status_code == 200
    # A collection token and an enrolled agent that must be revoked.
    assert client.post(f"/api/v1/settings/collection/clients/{cid}/token", headers=PA).status_code == 201
    aid = client.post("/api/v1/assets/", headers=PA, json={"hostname": "ret-01", "tenant_id": cid}).json()["id"]
    testing.owner_sql(
        "INSERT INTO asset_agents (id, asset_id, client_id, mode, credential_prefix, credential_hash,"
        " agent_version, hostname, machine_id, status, stale_alert_open, created_at)"
        " VALUES ($1, $2, $3, 'push', 'p', 'h', '1', 'ret-01', 'm', 'ok', false, now())",
        uuid.uuid4(), uuid.UUID(aid), uuid.UUID(cid))

    before = datetime.now(timezone.utc)
    r = client.post(f"/api/v1/clients/{cid}/deactivate", headers=PA)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_active"] is False and body["retention_days"] == 60
    deactivated = datetime.fromisoformat(body["deactivated_at"])
    purge = datetime.fromisoformat(body["purge_after"])
    assert deactivated >= before - timedelta(seconds=5)
    assert purge - deactivated == timedelta(days=60)
    assert body["deactivated_by"]

    tokens = testing.owner_sql("SELECT revoked_at FROM enrolment_tokens WHERE client_id=$1",
                               uuid.UUID(cid), fetch=True)
    agents = testing.owner_sql("SELECT revoked_at FROM asset_agents WHERE client_id=$1",
                               uuid.UUID(cid), fetch=True)
    assert tokens and all(t["revoked_at"] is not None for t in tokens)
    assert agents and all(a["revoked_at"] is not None for a in agents)
    assert _redis().exists(client_retention.deactivated_key(cid))

    # The client's own users are locked out at once, on every service.
    assert client.get(f"/api/v1/clients/{cid}", headers=ca).status_code == 401
    assert client.get("/api/v1/assets/", headers=testing.token("READ_ONLY", cid)).status_code == 401

    # Platform admins can still open it, read-only.
    detail = client.get(f"/api/v1/clients/{cid}", headers=PA)
    assert detail.status_code == 200 and detail.json()["purge_after"]
    assert client.put(f"/api/v1/clients/{cid}", headers=PA, json={"industry": "x"}).status_code == 409
    assert client.post(f"/api/v1/clients/{cid}/business-units", headers=PA, json={"name": "BU"}).status_code == 409
    assert client.post("/api/v1/assets/", headers=PA, json={"hostname": "new", "tenant_id": cid}).status_code == 409
    assert client.put(f"/api/v1/assets/{aid}", headers=PA, json={"os_version": "x"}).status_code == 409
    assert client.post(f"/api/v1/settings/collection/clients/{cid}/token", headers=PA).status_code == 409
    # A second deactivation is a conflict, not a new 60 days.
    assert client.post(f"/api/v1/clients/{cid}/deactivate", headers=PA).status_code == 409


def test_lists_hide_deactivated_clients_unless_asked(client):
    keep = _new_client(client)
    gone = _new_client(client)
    aid = client.post("/api/v1/assets/", headers=PA, json={"hostname": "hidden-01", "tenant_id": gone}).json()["id"]
    assert client.delete(f"/api/v1/clients/{gone}", headers=PA).status_code == 200

    def ids(params):
        r = client.get("/api/v1/clients/", headers=PA, params={"page_size": 200, **params})
        assert r.status_code == 200, r.text
        return {c["id"] for c in r.json()["items"]}

    assert keep in ids({}) and gone not in ids({})
    assert gone in ids({"status": "deactivated"}) and keep not in ids({"status": "deactivated"})
    assert {keep, gone} <= ids({"status": "all"})
    assert {keep, gone} <= ids({"include_inactive": True})
    assert client.get("/api/v1/clients/", headers=PA, params={"status": "nope"}).status_code == 422

    assets = client.get("/api/v1/assets/", headers=PA, params={"page_size": 200}).json()["items"]
    assert aid not in {a["id"] for a in assets}
    scoped = client.get("/api/v1/assets/", headers=PA, params={"client_id": gone}).json()["items"]
    assert aid in {a["id"] for a in scoped}


def test_restore_reverses_deactivation(client):
    cid = _new_client(client)
    assert client.post(f"/api/v1/clients/{cid}/restore", headers=PA).status_code == 409  # not deactivated
    assert client.post(f"/api/v1/clients/{cid}/deactivate", headers=PA).status_code == 200
    r = client.post(f"/api/v1/clients/{cid}/restore", headers=PA)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_active"] is True
    assert body["deactivated_at"] is None and body["purge_after"] is None and body["deactivated_by"] is None
    assert not _redis().exists(client_retention.deactivated_key(cid))
    # A fresh sign-in works again and the client is writable.
    assert client.get(f"/api/v1/clients/{cid}", headers=testing.token("CLIENT_ADMIN", cid)).status_code == 200
    assert client.put(f"/api/v1/clients/{cid}", headers=PA, json={"industry": "Retail"}).status_code == 200


def test_restore_refused_once_retention_has_ended(client):
    cid = _new_client(client)
    assert client.post(f"/api/v1/clients/{cid}/deactivate", headers=PA).status_code == 200
    testing.owner_sql("UPDATE clients SET purge_after = now() - interval '1 minute' WHERE id = $1", uuid.UUID(cid))
    assert client.post(f"/api/v1/clients/{cid}/restore", headers=PA).status_code == 409


def test_update_cannot_bypass_deactivation(client):
    cid = _new_client(client)
    r = client.put(f"/api/v1/clients/{cid}", headers=PA, json={"is_active": False})
    assert r.status_code == 422
    assert client.get(f"/api/v1/clients/{cid}", headers=PA).json()["is_active"] is True


def test_redis_down_changes_nothing(client):
    from unittest import mock

    cid = _new_client(client)
    with mock.patch("services.shared.client_retention.mark_deactivated", side_effect=ConnectionError("down")):
        assert client.post(f"/api/v1/clients/{cid}/deactivate", headers=PA).status_code == 503
    assert client.get(f"/api/v1/clients/{cid}", headers=PA).json()["is_active"] is True


def test_client_is_active_helper(client):
    cid = _new_client(client)

    async def check(value):
        from sqlalchemy.ext.asyncio import create_async_engine

        from app.config import settings

        engine = create_async_engine(settings.database_url)
        try:
            async with engine.connect() as conn:
                return await client_retention.client_is_active(conn, value)
        finally:
            await engine.dispose()

    assert asyncio.run(check(cid)) is True
    assert asyncio.run(check(None)) is True
    assert asyncio.run(check(str(uuid.uuid4()))) is True  # unknown client: nothing to block
    assert client.post(f"/api/v1/clients/{cid}/deactivate", headers=PA).status_code == 200
    # No tenant context on this connection: the owner function still sees the row.
    assert asyncio.run(check(cid)) is False
