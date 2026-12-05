"""alert-service API: lifecycle, escalation, policies, pipeline endpoints."""
import uuid

import pytest

from services.shared import testing

I = testing.internal()
PA = testing.token("PLATFORM_ADMIN")


@pytest.fixture(scope="module")
def tenant():
    cid = str(uuid.uuid4())
    return cid, str(uuid.uuid4()), testing.token("CLIENT_ADMIN", cid), testing.token("OPERATOR", cid), \
        testing.token("READ_ONLY", cid)


def new_alert(client, cid, aid, severity="critical", **kw):
    body = {"asset_id": aid, "client_id": cid, "severity": severity, "title": "Disk full",
            "description": "d", "category_key": "disk", "metric_key": "root", "metric_value": 97, **kw}
    r = client.post("/api/v1/alerts/", headers=I, json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_lifecycle(client, tenant):
    cid, aid, ca, op, ro = tenant
    assert client.post("/api/v1/alerts/", headers=op, json={}).status_code in (401, 403)
    a = new_alert(client, cid, aid)
    for params in ({}, {"severity": "critical"}, {"status": "open"}, {"asset_id": aid}, {"client_id": cid},
                   {"date_from": "2020-01-01T00:00:00Z", "date_to": "2099-01-01T00:00:00Z"}, {"page_size": 1}):
        r = client.get("/api/v1/alerts/", headers=ro, params=params)
        assert r.status_code == 200, (params, r.text)
    assert client.get("/api/v1/alerts/", headers=ro).json()["total"] >= 1
    assert client.get(f"/api/v1/alerts/{a}", headers=ro).json()["status"] == "open"
    assert client.get(f"/api/v1/alerts/{uuid.uuid4()}", headers=ro).status_code == 404
    assert client.put(f"/api/v1/alerts/{a}/acknowledge", headers=ro, json={}).status_code == 403
    assert client.put(f"/api/v1/alerts/{a}/acknowledge", headers=op, json={"note": "on it"}).json()["status"] == "acknowledged"
    assert client.put(f"/api/v1/alerts/{a}/acknowledge", headers=op, json={}).status_code in (400, 409, 422)
    assert client.put(f"/api/v1/alerts/{a}/resolve", headers=op, json={"note": "fixed"}).json()["status"] == "resolved"
    assert client.put(f"/api/v1/alerts/{a}/reopen", headers=op, json={}).json()["status"] in ("open", "reopened")
    r = client.put(f"/api/v1/alerts/{a}/restore-to-acknowledged", headers=op, json={})
    assert r.status_code in (200, 400, 409, 422)
    with testing.fake_http(lambda req: (200, {"items": []})):
        r = client.put(f"/api/v1/alerts/{a}/escalate", headers=op, json={})
        assert r.status_code in (200, 400, 409, 422), r.text
    for action in ("acknowledge", "resolve", "reopen", "escalate", "restore-to-acknowledged"):
        assert client.put(f"/api/v1/alerts/{uuid.uuid4()}/{action}", headers=op, json={}).status_code == 404
    # Other tenants see nothing (RLS).
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get(f"/api/v1/alerts/{a}", headers=other).status_code in (403, 404)
    assert client.get("/api/v1/alerts/", headers=other).json()["total"] == 0
    assert client.put(f"/api/v1/alerts/{a}/resolve", headers=other, json={}).status_code in (403, 404)


def test_pipeline_endpoints(client, tenant):
    cid, _, ca, op, ro = tenant
    aid = str(uuid.uuid4())
    up1, up2 = str(uuid.uuid4()), str(uuid.uuid4())
    f = [{"severity": "critical", "title": "Disk", "category_key": "disk", "metric_key": "root", "resource_key": "/"},
         {"severity": "warning", "title": "Mem", "category_key": "memory", "metric_key": "used"},
         {"severity": "info", "title": "skip"}]
    r = client.post("/api/v1/alerts/apply-latest", headers=I, json={"asset_id": aid, "client_id": cid, "upload_id": up1, "findings": f})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/alerts/apply-latest", headers=I, json={"asset_id": aid, "client_id": cid, "upload_id": up2, "findings": f[:1]})
    assert r.status_code == 200
    r = client.post("/api/v1/alerts/apply-latest", headers=I, json={"asset_id": aid, "client_id": cid, "upload_id": up1,
                                                                    "is_latest": False, "findings": f})
    assert r.status_code == 200
    assert client.post("/api/v1/alerts/promote-latest", headers=I, json={"asset_id": aid, "keep_upload_id": up1}).status_code == 200
    assert client.post("/api/v1/alerts/promote-latest", headers=I, json={"asset_id": aid}).status_code == 200
    assert client.delete(f"/api/v1/alerts/source-upload/{up2}", headers=I).json()["deleted"] >= 0
    assert client.delete(f"/api/v1/alerts/source-asset/{aid}", headers=I).json()["deleted"] >= 0
    assert client.delete(f"/api/v1/alerts/source-asset/{aid}", headers=op).status_code in (401, 403)


def test_policies(client, tenant):
    cid, aid, ca, op, ro = tenant
    body = {"client_id": cid, "name": "Crit", "severity_filter": "critical", "escalation_delay_minutes": 1,
            "notify_channels": ["email", "webhook"], "webhook_url": "https://hooks.example.com/x"}
    r = client.post("/api/v1/alerts/policies/", headers=ca, json=body)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert client.post("/api/v1/alerts/policies/", headers=ro, json=body).status_code == 403
    assert client.post("/api/v1/alerts/policies/", headers=ca, json={**body, "client_id": str(uuid.uuid4())}).status_code == 403
    assert client.get("/api/v1/alerts/policies/", headers=ro).json()["total"] >= 1
    assert client.get("/api/v1/alerts/policies/", headers=PA, params={"client_id": cid}).status_code == 200
    assert client.put(f"/api/v1/alerts/policies/{pid}", headers=ca, json={"name": "Crit2", "is_active": True}).json()["name"] == "Crit2"
    assert client.put(f"/api/v1/alerts/policies/{uuid.uuid4()}", headers=ca, json={"name": "x"}).status_code == 404
    # escalation dispatches through the policy (all outbound calls faked)
    a = new_alert(client, cid, aid)
    calls = []

    def handler(req):
        calls.append(str(req.url))
        if "notification-candidates" in str(req.url):
            return 200, {"items": [{"id": str(uuid.uuid4()), "email": "ops@example.com", "phone": "+447700900000",
                                    "full_name": "Ops", "role": "CLIENT_ADMIN", "client_id": cid}]}
        return 200, {"ok": True}
    with testing.fake_http(handler):
        r = client.put(f"/api/v1/alerts/{a}/escalate", headers=op, json={})
        assert r.status_code == 200, r.text
        assert r.json()["policies_matched"] >= 1
    assert calls
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.put(f"/api/v1/alerts/policies/{pid}", headers=other, json={"name": "x"}).status_code in (403, 404)
    assert client.delete(f"/api/v1/alerts/policies/{pid}", headers=ca).status_code == 204
    assert client.delete(f"/api/v1/alerts/policies/{pid}", headers=ca).status_code == 404


def test_health(client):
    assert client.get("/health").status_code == 200


def test_collection_stale_opens_once_and_resolves(client, tenant):
    cid, aid, _ca, _op, ro = tenant
    body = {"asset_id": aid, "client_id": cid, "hostname": "web-01", "open": True}
    assert client.post("/api/v1/alerts/collection-stale", json=body).status_code == 401
    first = client.post("/api/v1/alerts/collection-stale", headers=I, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["created"] == 1
    again = client.post("/api/v1/alerts/collection-stale", headers=I, json=body)
    assert again.json()["created"] == 0
    listed = client.get("/api/v1/alerts/", headers=ro, params={"asset_id": aid}).json()
    match = [item for item in listed["items"] if item.get("metric_key") == "collection.check_in"]
    assert match and match[0]["status"] == "open"
    closed = client.post("/api/v1/alerts/collection-stale", headers=I, json={**body, "open": False})
    assert closed.json()["resolved"] == 1
    listed = client.get("/api/v1/alerts/", headers=ro, params={"asset_id": aid}).json()
    match = [item for item in listed["items"] if item.get("metric_key") == "collection.check_in"]
    assert match and match[0]["status"] == "resolved"
