"""Zoho CRM sync: matching, normalisation, auth, errors (Zoho is faked)."""
import uuid

import pytest

from services.shared import testing

PA = testing.token("PLATFORM_ADMIN")


@pytest.fixture
def zoho(monkeypatch):
    from app.config import settings
    from services.shared import zoho_oauth

    zoho_oauth.clear_cache()
    for k, v in {"zoho_client_id": "cid", "zoho_client_secret": "sec", "zoho_refresh_token": "ref",
                 "zoho_default_country_code": "+44"}.items():
        monkeypatch.setattr(settings, k, v)
    return settings


def test_normalise_phone():
    from app.services.zoho_crm import normalise_phone
    assert normalise_phone("+44 7700 900123") == "+447700900123"
    assert normalise_phone("0044 7700 900123") == "+447700900123"
    assert normalise_phone("07700 900123", "+44") == "+447700900123"
    assert normalise_phone("2348012345678") == "+2348012345678"
    assert normalise_phone("abc") is None and normalise_phone(None) is None


def test_not_configured(client):
    assert client.get("/api/v1/clients/crm-sync/status", headers=PA).json()["configured"] is False
    assert client.post("/api/v1/clients/crm-sync", headers=PA).status_code == 503
    cid = str(uuid.uuid4())
    assert client.post("/api/v1/clients/crm-sync", headers=testing.token("CLIENT_ADMIN", cid)).status_code == 403


def test_sync_matches_and_updates(client, zoho):
    name = "Zoho Match " + uuid.uuid4().hex[:6]
    r = client.post("/api/v1/clients/", headers=PA, json={"name": name})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    linked = client.post("/api/v1/clients/", headers=PA, json={"name": "Linked " + uuid.uuid4().hex[:6],
                                                               "zoho_account_id": "Z-LINKED"}).json()["id"]
    pages = {
        1: {"data": [{"id": "Z-1", "Account_Name": name.upper(), "WhatsApp_Number": "07700 900123"},
                     {"id": "Z-LINKED", "Account_Name": "renamed in crm", "Phone": "+234 801 234 5678"}],
            "info": {"more_records": True}},
        2: {"data": [{"id": "Z-9", "Account_Name": "Nobody Ltd", "WhatsApp_Number": "1"},
                     {"id": "Z-1x", "Account_Name": name, "WhatsApp_Number": "x"}], "info": {"more_records": False}},
    }

    def handler(req):
        url = str(req.url)
        if "oauth/v2/token" in url:
            return 200, {"access_token": "minted"}
        if "/Accounts" in url:
            assert req.headers["authorization"] == "Zoho-oauthtoken minted"
            return 200, pages[int(req.url.params["page"])]
        return 200, {}
    with testing.fake_http(handler):
        r = client.post("/api/v1/clients/crm-sync", headers=PA)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["fetched"] == 4 and s["matched"] == 2 and s["updated"] == 2 and "Nobody Ltd" in s["unmatched"]
    c = client.get(f"/api/v1/clients/{cid}", headers=PA).json()
    assert c["whatsapp_number"] == "+447700900123" and c["zoho_account_id"] == "Z-1" and c["crm_synced_at"]
    assert client.get(f"/api/v1/clients/{linked}", headers=PA).json()["whatsapp_number"] == "+2348012345678"


def test_sync_errors(client, zoho, monkeypatch):
    with testing.fake_http(lambda req: (401, {"error": "invalid_code"})):
        assert client.post("/api/v1/clients/crm-sync", headers=PA).status_code == 502
    monkeypatch.setattr(zoho, "zoho_client_id", "")
    monkeypatch.setattr(zoho, "zoho_access_token", "static")
    with testing.fake_http(lambda req: (500, {})):
        assert client.post("/api/v1/clients/crm-sync", headers=PA).status_code == 502
    with testing.fake_http(lambda req: (204, "")):
        assert client.post("/api/v1/clients/crm-sync", headers=PA).json()["fetched"] == 0


def test_whatsapp_number_validation(client):
    assert client.post("/api/v1/clients/", headers=PA, json={"name": "bad", "whatsapp_number": "0770"}).status_code == 422


def test_status_reports_last_run(client, zoho):
    with testing.fake_http(lambda req: (200, {"access_token": "t"} if "oauth" in str(req.url) else {"data": [], "info": {}})):
        assert client.post("/api/v1/clients/crm-sync", headers=PA).status_code == 200
    st = client.get("/api/v1/clients/crm-sync/status", headers=PA).json()
    assert st["configured"] is True and st["last_run"]["ok"] is True and st["last_run"]["trigger"] == "manual"
    assert "linked_clients" in st and st["module"]
    from services.shared import zoho_oauth

    zoho_oauth.clear_cache()
    with testing.fake_http(lambda req: (401, {"error": "invalid_code"})):
        assert client.post("/api/v1/clients/crm-sync", headers=PA).status_code == 502
    st = client.get("/api/v1/clients/crm-sync/status", headers=PA).json()
    assert st["last_run"]["ok"] is False and "invalid_code" in st["last_run"]["error"]

