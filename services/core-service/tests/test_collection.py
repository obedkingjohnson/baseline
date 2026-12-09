"""Automatic collection settings, tokens, and the stale check-in alert."""

import uuid
from datetime import datetime, timedelta, timezone

from services.shared import testing
from services.shared.collection import hash_secret

PA = testing.token("PLATFORM_ADMIN")


def _client(client, name="Acme"):
    response = client.post("/api/v1/clients/", headers=PA, json={
        "name": name + " " + uuid.uuid4().hex[:6], "industry": "Tech", "contact_email": "a@example.com",
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_collection_is_off_until_a_client_opts_in(client):
    cid = _client(client)
    other = testing.token("CLIENT_ADMIN", cid)
    view = client.get("/api/v1/settings/collection", headers=other)
    assert view.status_code == 200, view.text
    body = view.json()
    assert body["automation_enabled"] is False
    assert body["refresh"]["available"] is False
    assert body["refresh"]["seconds"] == 0
    row = body["clients"][0]
    assert row["mode"] == "off"
    assert row["commands"] == {}
    assert "Manual" not in view.text
    saved = client.put(f"/api/v1/settings/collection/clients/{cid}", headers=other, json={
        "mode": "scheduled", "schedule_seconds": 21600, "stale_after_seconds": 86400,
    })
    assert saved.status_code == 200, saved.text
    chosen = saved.json()["clients"][0]
    assert chosen["mode"] == "scheduled"
    assert chosen["schedule_seconds"] == 21600
    assert "scheduled" in chosen["commands"]
    assert chosen["commands"]["scheduled"]["install"] is None
    assert "curl" in chosen["commands"]["scheduled"]["uninstall"]["linux"]
    stranger = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.put(f"/api/v1/settings/collection/clients/{cid}", headers=stranger, json={"mode": "off"}).status_code == 403


def test_token_is_shown_once_and_can_be_revoked(client):
    cid = _client(client, "Token")
    created = client.post(f"/api/v1/settings/collection/clients/{cid}/token", headers=PA)
    assert created.status_code == 201, created.text
    raw = created.json()["token"]
    assert raw.startswith("bl_enr_")
    created_row = [row for row in created.json()["clients"] if row["id"] == cid][0]
    assert created_row["commands"] == {}
    listed = client.get("/api/v1/settings/collection", headers=PA)
    text = listed.text
    assert raw not in text
    stored = testing.owner_sql(
        "SELECT token_hash, prefix, revoked_at FROM enrolment_tokens WHERE client_id=$1",
        uuid.UUID(cid), fetch=True,
    )
    assert stored[0]["token_hash"] == hash_secret(raw)
    assert stored[0]["revoked_at"] is None
    assert client.delete(f"/api/v1/settings/collection/clients/{cid}/token", headers=PA).status_code == 204
    revoked = testing.owner_sql(
        "SELECT revoked_at FROM enrolment_tokens WHERE client_id=$1", uuid.UUID(cid), fetch=True,
    )
    assert revoked[0]["revoked_at"] is not None


def test_asset_override_and_refresh(client):
    cid = _client(client, "Asset")
    asset = client.post("/api/v1/assets/", headers=PA, json={"hostname": "web-01", "tenant_id": cid})
    assert asset.status_code == 201, asset.text
    aid = asset.json()["id"]
    updated = client.put(f"/api/v1/settings/collection/assets/{aid}", headers=PA, json={"mode": "always_on"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["mode"] == "always_on"
    assert updated.json()["effective_mode"] == "always_on"
    assert updated.json()["live_enabled"] is False
    turned_on = client.put(f"/api/v1/settings/collection/clients/{cid}", headers=PA, json={
        "mode": "always_on", "live_enabled": True, "live_interval_seconds": 15,
    })
    assert turned_on.status_code == 200, turned_on.text
    saved_client = [row for row in turned_on.json()["clients"] if row["id"] == cid][0]
    assert saved_client["live_enabled"] is True
    assert saved_client["live_interval_seconds"] == 15
    override = client.put(f"/api/v1/settings/collection/assets/{aid}", headers=PA, json={"mode": "always_on", "live_mode": "off"})
    assert override.status_code == 200, override.text
    assert override.json()["live_enabled"] is False
    assert updated.json()["automated"] is True
    view = client.get("/api/v1/settings/collection", headers=PA)
    mine = [row for row in view.json()["clients"] if row["id"] == cid][0]
    assert mine["assets"][0]["effective_mode"] == "always_on"
    assert view.json()["automation_enabled"] is True
    refresh = client.put("/api/v1/settings/collection/refresh", headers=PA, json={"value": "30"})
    assert refresh.status_code == 200, refresh.text
    assert refresh.json()["seconds"] == 30
    assert client.put("/api/v1/settings/collection/refresh", headers=PA, json={"value": "nope"}).status_code == 422
    assert client.put(f"/api/v1/settings/collection/assets/{aid}", headers=PA, json={"mode": "manual"}).status_code == 422


def test_stale_check_in_opens_and_clears_an_alert(client):
    cid = _client(client, "Stale")
    aid = uuid.uuid4()
    testing.owner_sql(
        "INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at) "
        "VALUES ($1,$2,'stale-host','UNKNOWN',now(),now())",
        aid, uuid.UUID(cid),
    )
    testing.owner_sql(
        "INSERT INTO collection_client_settings (client_id, default_mode, stale_after_seconds) "
        "VALUES ($1,'scheduled',900)",
        uuid.UUID(cid),
    )
    old = datetime.now(timezone.utc) - timedelta(hours=5)
    testing.owner_sql(
        "INSERT INTO asset_agents (id, asset_id, client_id, mode, credential_prefix, credential_hash, "
        "hostname, machine_id, status, last_check_in, created_at) "
        "VALUES ($1,$2,$3,'scheduled','bl_ast_test',$4,'stale-host','mid','online',$5,now())",
        uuid.uuid4(), aid, uuid.UUID(cid), "a" * 64, old,
    )
    from app.config import settings
    from app.database import async_session_factory
    from app.services.collection_admin import sweep_stale
    from services.shared import rls

    async def sweep():
        with rls.system_context():
            async with async_session_factory() as session:
                return await sweep_stale(session, settings)

    def run_sweep():
        return client.portal.call(sweep)

    with testing.fake_http() as http:
        opened = run_sweep()
        assert opened == 1
        assert http.calls and http.calls[0].url.path.endswith("/collection-stale")
        body = http.calls[0].content
        assert b"bl_enr_" not in body
    flag = testing.owner_sql(
        "SELECT stale_alert_open, status FROM asset_agents WHERE asset_id=$1", aid, fetch=True,
    )
    assert flag[0]["stale_alert_open"] is True
    assert flag[0]["status"] == "stale"
    with testing.fake_http() as http:
        assert run_sweep() == 0
        assert http.calls == []
    testing.owner_sql("UPDATE asset_agents SET last_check_in=now() WHERE asset_id=$1", aid)
    with testing.fake_http():
        run_sweep()
    cleared = testing.owner_sql(
        "SELECT stale_alert_open, status FROM asset_agents WHERE asset_id=$1", aid, fetch=True,
    )
    assert cleared[0]["stale_alert_open"] is False
    assert cleared[0]["status"] == "online"
