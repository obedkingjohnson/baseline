"""Maintenance windows, on-call rotation, alert grouping and the SMS provider."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services.shared import testing

I = testing.internal()
NOW = datetime.now(timezone.utc)


def iso(dt):
    return dt.isoformat()


@pytest.fixture
def tenant():
    cid = str(uuid.uuid4())
    return cid, testing.token("CLIENT_ADMIN", cid), testing.token("OPERATOR", cid), testing.token("READ_ONLY", cid)


def alert(client, cid, aid, category="disk"):
    r = client.post("/api/v1/alerts/", headers=I, json={"asset_id": aid, "client_id": cid, "severity": "critical",
                                                        "title": "Disk full", "category_key": category})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def policy(client, ca, cid, channels):
    r = client.post("/api/v1/alerts/policies/", headers=ca, json={
        "client_id": cid, "name": "p", "severity_filter": "critical", "escalation_delay_minutes": 1,
        "notify_channels": channels})
    assert r.status_code == 201, r.text


def test_maintenance_window_crud_and_suppression(client, tenant):
    cid, ca, op, ro = tenant
    aid = str(uuid.uuid4())
    body = {"client_id": cid, "name": "Patch night", "starts_at": iso(NOW - timedelta(minutes=5)),
            "ends_at": iso(NOW + timedelta(hours=1))}
    assert client.post("/api/v1/alerts/maintenance-windows", headers=ro, json=body).status_code == 403
    assert client.post("/api/v1/alerts/maintenance-windows", headers=op,
                       json={**body, "client_id": str(uuid.uuid4())}).status_code == 403
    assert client.post("/api/v1/alerts/maintenance-windows", headers=op,
                       json={**body, "ends_at": body["starts_at"]}).status_code == 422
    assert client.post("/api/v1/alerts/maintenance-windows", headers=op,
                       json={**body, "starts_at": "2026-01-01T00:00:00"}).status_code == 422
    r = client.post("/api/v1/alerts/maintenance-windows", headers=op, json=body)
    assert r.status_code == 201 and r.json()["active"] is True
    wid = r.json()["id"]
    assert [w["id"] for w in client.get("/api/v1/alerts/maintenance-windows", headers=ro).json()] == [wid]
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get("/api/v1/alerts/maintenance-windows", headers=other).json() == []
    assert client.delete(f"/api/v1/alerts/maintenance-windows/{wid}", headers=other).status_code in (403, 404)

    policy(client, ca, cid, ["webhook", "in_app"])
    a = alert(client, cid, aid)
    with testing.fake_http() as f:
        r = client.put(f"/api/v1/alerts/{a}/escalate", headers=op, json={})
    assert r.status_code == 200, r.text
    assert r.json()["notifications_sent"] == 0 and "maintenance window" in r.json()["errors"][0]
    assert not [c for c in f.calls if "hooks" in str(c.url)]

    # The automatic pass leaves alerts alone during the window.
    from services.shared import rls
    from app.services import escalation_worker as ew
    b = alert(client, cid, aid, "cpu")
    testing.owner_sql("UPDATE alerts SET created_at = now() - interval '1 hour' WHERE id = $1", uuid.UUID(b))

    async def go():
        with rls.system_context():
            await ew.run_escalation_pass()
    with testing.fake_http():
        client.portal.call(go)
    assert testing.owner_sql("SELECT status FROM alerts WHERE id=$1", uuid.UUID(b), fetch=True)[0]["status"] == "OPEN"

    assert client.delete(f"/api/v1/alerts/maintenance-windows/{wid}", headers=op).status_code == 204
    assert client.delete(f"/api/v1/alerts/maintenance-windows/{wid}", headers=op).status_code == 404
    assert client.get("/api/v1/alerts/maintenance-windows", headers=ro, params={"include_past": True}).json() == []


def test_maintenance_window_update(client, tenant):
    """PUT edits every field, with the same roles and tenancy rules as create."""
    cid, ca, op, ro = tenant
    url = "/api/v1/alerts/maintenance-windows"
    body = {"client_id": cid, "name": "Upgrade", "reason": "Routine update",
            "starts_at": iso(NOW + timedelta(hours=1)), "ends_at": iso(NOW + timedelta(hours=2))}
    r = client.post(url, headers=op, json=body)
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    aid = str(uuid.uuid4())
    edit = {**body, "asset_id": aid, "name": "Upgrade v2", "reason": "Routine update, extended",
            "starts_at": iso(NOW - timedelta(minutes=5)), "ends_at": iso(NOW + timedelta(hours=3))}

    assert client.put(f"{url}/{wid}", headers=ro, json=edit).status_code == 403
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.put(f"{url}/{wid}", headers=other, json=edit).status_code in (403, 404)
    assert client.put(f"{url}/{wid}", headers=op, json={**edit, "client_id": str(uuid.uuid4())}).status_code == 403
    assert client.put(f"{url}/{wid}", headers=op, json={**edit, "ends_at": edit["starts_at"]}).status_code == 422
    assert client.put(f"{url}/{uuid.uuid4()}", headers=op, json=edit).status_code == 404

    r = client.put(f"{url}/{wid}", headers=op, json=edit)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["id"] == wid and out["name"] == "Upgrade v2" and out["reason"] == "Routine update, extended"
    assert out["asset_id"] == aid and out["active"] is True
    listed = client.get(url, headers=ro).json()
    assert [(w["id"], w["name"], w["asset_id"]) for w in listed] == [(wid, "Upgrade v2", aid)]

    # Back to every asset of the client, and an admin may edit it too.
    r = client.put(f"{url}/{wid}", headers=ca, json={**edit, "asset_id": None})
    assert r.status_code == 200 and r.json()["asset_id"] is None
    assert client.delete(f"{url}/{wid}", headers=op).status_code == 204


def test_oncall_rotation_and_paging(client, tenant, monkeypatch):
    cid, ca, op, ro = tenant
    members = [{"name": "Ada", "email": "ada@example.com", "phone": "+447700900001"},
               {"name": "Bo", "email": "bo@example.com", "phone": "+447700900002"}]
    body = {"client_id": cid, "name": "Primary", "members": members, "rotation_hours": 24,
            "starts_at": iso(NOW - timedelta(hours=25))}
    assert client.post("/api/v1/alerts/oncall", headers=ro, json=body).status_code == 403
    assert client.post("/api/v1/alerts/oncall", headers=op,
                       json={**body, "members": [{"name": "x", "phone": "07700"}]}).status_code == 422
    r = client.post("/api/v1/alerts/oncall", headers=op, json=body)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    cur = r.json()["current"]
    assert cur["primary"]["name"] == "Bo" and cur["backup"]["name"] == "Ada"  # second shift
    r = client.put(f"/api/v1/alerts/oncall/{sid}", headers=op, json={**body, "starts_at": iso(NOW)})
    assert r.json()["current"]["primary"]["name"] == "Ada"
    assert len(client.get("/api/v1/alerts/oncall", headers=ro).json()) == 1
    assert client.get("/api/v1/alerts/oncall", headers=testing.token("CLIENT_ADMIN", str(uuid.uuid4()))).json() == []

    from app.services import notification_service as ns
    from app.services import sms
    monkeypatch.setattr(ns.settings, "sms_provider", "twilio")
    monkeypatch.setattr(ns.settings, "twilio_account_sid", "ACtest")
    monkeypatch.setattr(ns.settings, "twilio_auth_token", "tok")
    monkeypatch.setattr(ns.settings, "twilio_from_number", "+15005550006")
    assert isinstance(sms.get_provider(), sms.TwilioProvider)
    policy(client, ca, cid, ["sms"])
    a = alert(client, cid, str(uuid.uuid4()))
    with testing.fake_http(lambda req: (201, {"sid": "SM1"}) if "twilio" in str(req.url) else (200, {"items": []})) as f:
        r = client.put(f"/api/v1/alerts/{a}/escalate", headers=op, json={})
    assert r.status_code == 200 and r.json()["notifications_sent"] == 1, r.text
    sent = [c for c in f.calls if "twilio" in str(c.url)]
    assert len(sent) == 1 and b"%2B447700900001" in sent[0].content
    # A re-escalation (after reopening) also pages the backup.
    assert client.put(f"/api/v1/alerts/{a}/resolve", headers=op, json={}).status_code == 200
    assert client.put(f"/api/v1/alerts/{a}/reopen", headers=op, json={}).status_code == 200
    with testing.fake_http(lambda req: (201, {}) if "twilio" in str(req.url) else (200, {"items": []})) as f:
        r = client.put(f"/api/v1/alerts/{a}/escalate", headers=op, json={})
    assert r.status_code == 200, r.text
    assert len([c for c in f.calls if "twilio" in str(c.url)]) == 2
    assert client.delete(f"/api/v1/alerts/oncall/{sid}", headers=op).status_code == 204


def test_on_call_pure():
    from app.services.ops_service import on_call
    s = SimpleNamespace(members=[], rotation_hours=1, starts_at=NOW)
    assert on_call(s)["primary"] is None
    s = SimpleNamespace(members=[{"name": "solo"}], rotation_hours=1, starts_at=NOW + timedelta(hours=3))
    assert on_call(s) ["primary"]["name"] == "solo" and on_call(s)["backup"] is None
    s = SimpleNamespace(members=[{"name": n} for n in "abc"], rotation_hours=2, starts_at=NOW - timedelta(hours=5))
    assert on_call(s)["primary"]["name"] == "c" and on_call(s)["backup"]["name"] == "a"


def test_grouping_suppresses_duplicates(client, tenant):
    cid, ca, op, ro = tenant
    aid = str(uuid.uuid4())
    policy(client, ca, cid, ["webhook"])
    client.put("/api/v1/alerts/policies/x", headers=ca, json={})  # harmless 404/422
    first, second = alert(client, cid, aid), alert(client, cid, aid)
    alert(client, cid, aid, "memory")
    with testing.fake_http():
        r1 = client.put(f"/api/v1/alerts/{first}/escalate", headers=op, json={})
        r2 = client.put(f"/api/v1/alerts/{second}/escalate", headers=op, json={})
    assert r1.status_code == r2.status_code == 200
    assert "grouped with alert" in r2.json()["errors"][0] and r2.json()["notifications_sent"] == 0
    g = client.get("/api/v1/alerts/groups", headers=ro).json()
    assert g["total"] == 2
    disk = next(x for x in g["items"] if x["category_key"] == "disk")
    assert disk["count"] == 2 and disk["severity"] == "critical" and set(disk["alert_ids"]) == {first, second}
    assert client.get("/api/v1/alerts/groups", headers=testing.token("CLIENT_ADMIN", str(uuid.uuid4()))).json()["total"] == 0


def test_sms_provider_paths(monkeypatch):
    from app.services import sms
    run = asyncio.run
    assert isinstance(sms.get_provider(), sms.NullProvider)
    assert run(sms.send_sms("+447700900000", "x")) is False
    monkeypatch.setattr(sms.get_settings(), "sms_provider", "twilio")
    assert isinstance(sms.get_provider(), sms.NullProvider)  # incomplete config
    t = sms.TwilioProvider("AC1", "tok", "+15005550006")
    assert run(t.send("07700900000", "x")) is False
    assert run(t.send("+447700900000", "x", whatsapp=True)) is False
    with testing.fake_http(lambda r: (400, {"code": 21211})):
        assert run(t.send("+447700900000", "x")) is False
    w = sms.TwilioProvider("AC1", "tok", "+15005550006", "whatsapp:+14155238886")
    with testing.fake_http(lambda r: (201, {})) as f:
        assert run(w.send("+447700900000", "y" * 3000, whatsapp=True)) is True
    assert b"whatsapp%3A%2B447700900000" in f.calls[0].content
    import httpx

    def boom(r):
        raise httpx.ConnectError("down")
    with testing.fake_http(boom):
        assert run(t.send("+447700900000", "x")) is False


def test_whatsapp_goes_to_client_crm_number(client, monkeypatch):
    cid = str(uuid.uuid4())
    testing.owner_sql("INSERT INTO clients (id,name,is_active,whatsapp_number,created_at,updated_at)"
                      " VALUES ($1,'W',true,'+447700900555',now(),now())", uuid.UUID(cid))
    ca, op = testing.token("CLIENT_ADMIN", cid), testing.token("OPERATOR", cid)
    from app.services import notification_service as ns
    for k, v in {"sms_provider": "twilio", "twilio_account_sid": "AC1", "twilio_auth_token": "t",
                 "twilio_from_number": "+15005550006", "twilio_whatsapp_from": "whatsapp:+14155238886"}.items():
        monkeypatch.setattr(ns.settings, k, v)
    policy(client, ca, cid, ["whatsapp"])
    a = alert(client, cid, str(uuid.uuid4()))
    with testing.fake_http(lambda req: (201, {}) if "twilio" in str(req.url) else (200, {"items": []})) as f:
        r = client.put(f"/api/v1/alerts/{a}/escalate", headers=op, json={})
    assert r.status_code == 200 and r.json()["notifications_sent"] == 1, r.text
    assert b"whatsapp%3A%2B447700900555" in [c for c in f.calls if "twilio" in str(c.url)][0].content
