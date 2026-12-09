"""Dashboard documents, templates, and the save API."""

import json

from services.shared import testing
from app.services.dashboards import templates, validate_document

PA = testing.token("PLATFORM_ADMIN")


def test_templates_cover_the_four_hosts_and_long_ranges_do_not_refresh():
    keys = {item["key"] for item in templates()}
    assert keys == {"fleet", "linux", "windows", "aix"}
    document = validate_document({"time": {"preset": "7d"}, "refresh": 15, "panels": [
        {"type": "line", "title": "CPU", "metric": "cpu.used_pct"},
    ]})
    assert document["refresh"] == 0
    assert document["panels"][0]["aggregation"] == "avg"
    live = validate_document({"time": {"preset": "15m"}, "refresh": 15, "panels": [
        {"type": "gauge", "title": "Memory", "metric": "mem.used_pct", "thresholds": [{"value": 90}]},
    ]})
    assert live["refresh"] == 15
    try:
        validate_document({"panels": [{"type": "pie"}]})
    except ValueError as exc:
        assert "chart" in str(exc)
    else:
        raise AssertionError("unknown panel type was accepted")


def test_dashboard_round_trip_import_and_share(client):
    created = client.post("/api/v1/live/dashboards", headers=PA, json={
        "name": "Estate", "template_key": "fleet", "shared": True,
    })
    assert created.status_code == 201, created.text
    dashboard_id = created.json()["id"]
    loaded = client.get(f"/api/v1/live/dashboards/{dashboard_id}", headers=PA)
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["document"]["panels"]
    exported = loaded.json()["document"]
    imported = client.post("/api/v1/live/dashboards/import", headers=PA, json={
        "name": "Imported", "document": exported, "shared": False,
    })
    assert imported.status_code == 201, imported.text
    listing = client.get("/api/v1/live/dashboards", headers=PA)
    assert {row["name"] for row in listing.json()["dashboards"]} >= {"Estate", "Imported"}
    updated = client.put(f"/api/v1/live/dashboards/{dashboard_id}", headers=PA, json={
        "name": "Estate renamed", "shared": True, "document": exported,
    })
    assert updated.status_code == 200, updated.text
    assert client.delete(f"/api/v1/live/dashboards/{dashboard_id}", headers=PA).status_code == 204
    assert json.loads(client.get("/api/v1/live/dashboards/templates", headers=PA).text)["templates"]
