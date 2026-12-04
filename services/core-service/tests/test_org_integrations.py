"""Organisation details per tenant (no hard-coded name) and integration status."""
import uuid

from services.shared import testing

PA = testing.token("PLATFORM_ADMIN")


def test_platform_org_is_editable_and_not_hardcoded(client, monkeypatch):
    monkeypatch.setenv("ORGANIZATION_NAME", "Acme Operator Ltd")
    r = client.get("/api/v1/settings/organization", headers=PA)
    assert r.status_code == 200
    assert "Example Client" not in r.text
    r = client.put("/api/v1/settings/organization", headers=PA, json={
        "name": "Operator Plc", "industry": "Telecoms", "website": "op.example.com", "country": "UK",
        "address": {"city": "Leicester"}})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["name"] == "Operator Plc" and d["industry"] == "Telecoms" and d["address"]["city"] == "Leicester"
    # Partial update keeps other fields.
    d = client.put("/api/v1/settings/organization", headers=PA, json={"description": "x"}).json()
    assert d["name"] == "Operator Plc" and d["description"] == "x"
    assert client.put("/api/v1/settings/organization", headers=PA, json={"name": "  "}).status_code == 422


def test_client_org_comes_from_client_record_and_is_isolated(client):
    name = "Org Client " + uuid.uuid4().hex[:6]
    cid = client.post("/api/v1/clients/", headers=PA, json={"name": name, "industry": "Banking"}).json()["id"]
    other = client.post("/api/v1/clients/", headers=PA, json={"name": "Other " + uuid.uuid4().hex[:6]}).json()["id"]
    ca = testing.token("CLIENT_ADMIN", cid)
    cb = testing.token("CLIENT_ADMIN", other)
    d = client.get("/api/v1/settings/organization", headers=ca).json()
    assert d["name"] == name and d["industry"] == "Banking"
    r = client.put("/api/v1/settings/organization", headers=ca, json={
        "name": name + " Renamed", "contact_email": "ops@example.com", "support_email": "help@example.com"})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/v1/clients/{cid}", headers=PA).json()["name"] == name + " Renamed"
    # Another tenant's settings are untouched.
    o = client.get("/api/v1/settings/organization", headers=cb).json()
    assert o["support_email"] in ("", None) and o["name"].startswith("Other ")


def test_integrations_status_has_no_secrets(client, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.zoho.eu")
    monkeypatch.setenv("SMTP_USERNAME", "reports@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secret-value")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "")
    r = client.get("/api/v1/settings/integrations", headers=PA)
    assert r.status_code == 200
    items = {i["id"]: i for i in r.json()["items"]}
    assert items["smtp"]["configured"] is True and items["twilio_sms"]["configured"] is False
    assert {"zoho_crm", "zoho_mail", "microsoft_sso", "siem", "twilio_whatsapp"} <= set(items)
    assert "super-secret-value" not in r.text
    cid = str(uuid.uuid4())
    assert client.get("/api/v1/settings/integrations", headers=testing.token("CLIENT_ADMIN", cid)).status_code == 403
