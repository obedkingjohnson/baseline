"""Licensee workspace settings."""
import uuid

from services.shared import testing
from services.shared.organisation import yaml_dumps


def test_workspace_branding_grades_and_public_view(client):
    admin = testing.token("PLATFORM_ADMIN")
    saved = client.put("/api/v1/settings/workspace", headers=admin, json={
        "product_name": "Northwind Check",
        "primary_color": "#112233",
        "login_title": "Sign in to Northwind",
        "email_sender_name": "Northwind Ops",
    })
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["product_name"] == "Northwind Check"
    assert body["primary_color"] == "#112233"
    public = client.get("/api/v1/settings/workspace/public").json()
    assert public["product_name"] == "Northwind Check"
    assert "email_sender_name" not in public
    grades = client.put("/api/v1/settings/grades", headers=admin, json={"items": [
        {"key": "Critical", "label": "Severe", "color": "#990000", "scored": True},
        {"key": "Informational", "label": "Note", "color": "#333333", "scored": True},
    ]})
    assert grades.status_code == 200
    by_key = {row["key"]: row for row in grades.json()["items"]}
    assert by_key["Critical"]["label"] == "Severe"
    assert by_key["Informational"]["scored"] is False
    assert client.put("/api/v1/settings/workspace", headers=testing.token("OPERATOR")).status_code == 403


def test_rulebooks_templates_notifications_and_fields(client):
    admin = testing.token("PLATFORM_ADMIN")
    created = client.post("/api/v1/settings/rulebooks", headers=admin, json={
        "name": "Lab rulebook",
        "definition": {"fail_grades": ["Critical"], "alert_grades": ["Critical"], "enabled": {}, "thresholds": {}, "site": {}},
    })
    assert created.status_code == 201, created.text
    rulebook_id = created.json()["id"]
    exported = client.get(f"/api/v1/settings/rulebooks/{rulebook_id}/export", headers=admin, params={"format": "yaml"})
    assert exported.status_code == 200
    assert "Lab rulebook" in exported.text
    imported = client.post("/api/v1/settings/rulebooks/import", headers=admin, json={
        "document": yaml_dumps({"name": "Imported book", "definition": {"fail_grades": ["Critical"]}}),
    })
    assert imported.status_code == 201, imported.text
    assert client.delete(f"/api/v1/settings/rulebooks/{rulebook_id}", headers=admin).status_code == 204

    template = client.post("/api/v1/settings/report-templates", headers=admin, json={
        "name": "Client ready",
        "intro": "Prepared for {{client_name}}.",
        "is_default": True,
        "sections": [{"id": "cover", "enabled": True}, {"id": "appendix", "enabled": False}],
    })
    assert template.status_code == 201, template.text
    preview = client.post("/api/v1/settings/report-templates/preview", headers=admin, json={
        "name": "Client ready", "intro": "Prepared for {{client_name}}.",
        "variables": {"client_name": "Northwind Systems", "score": "91"},
    })
    assert preview.status_code == 200
    assert "Northwind Systems" in preview.json()["html"]
    assert "91" in preview.json()["html"]

    notes = client.put("/api/v1/settings/notification-templates", headers=admin, json={
        "email": {"alert_subject": "{{asset}} is {{grade}}"},
        "sms": {"alert_body": "SMS {{asset}}"},
        "whatsapp": {"alert_body": "WA {{client_name}}"},
    })
    assert notes.status_code == 200
    assert notes.json()["sms"]["alert_body"] == "SMS {{asset}}"
    fields = client.put("/api/v1/settings/custom-fields", headers=admin, json={
        "client": [{"key": "contract", "label": "Contract", "type": "text"}],
        "asset": [{"key": "rack", "label": "Rack", "type": "select", "options": ["A", "B"]}],
    })
    assert fields.status_code == 200
    assert fields.json()["asset"][0]["options"] == ["A", "B"]
    assert client.get("/api/v1/settings/parsers", headers=admin).json()["items"][0]["platform"] == "aix"

    client_id = client.post("/api/v1/clients/", headers=admin, json={
        "name": f"Tagged {uuid.uuid4().hex[:6]}", "tags": ["priority"], "custom_fields": {"contract": "gold"},
    })
    assert client_id.status_code == 201, client_id.text
    assert client_id.json()["tags"] == ["priority"]
    assert client_id.json()["custom_fields"]["contract"] == "gold"
