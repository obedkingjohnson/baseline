"""Metric rules: threshold duration, dedupe, resolve, silence, and channels."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from services.shared import testing
from app.services.metric_eval import decide, is_silenced, offline_breach, rate_breach, threshold_breach
from app.services.notification_service import slack_message, teams_card

PA = testing.token("PLATFORM_ADMIN")
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def test_threshold_needs_the_full_duration_and_rate_uses_per_minute():
    points = [(NOW - timedelta(minutes=5), 95.0), (NOW - timedelta(minutes=1), 96.0), (NOW, 97.0)]
    assert threshold_breach(points, "gt", 90, 300, NOW)[0] is True
    assert threshold_breach([(NOW, 99.0)], "gt", 90, 300, NOW)[0] is False
    assert threshold_breach(points, "lt", 90, 300, NOW)[0] is False
    rising = [(NOW - timedelta(minutes=10), 10.0), (NOW, 30.0)]
    breach, rate = rate_breach(rising, "gt", 1, 600, NOW)
    assert breach is True
    assert rate == pytest.approx(2.0)
    assert offline_breach(None, 60, NOW)[0] is True
    assert offline_breach(NOW - timedelta(seconds=10), 60, NOW)[0] is False
    action, _value = decide("threshold", points=points, operator="gt", threshold=90, duration=300,
                            now=NOW, last_seen=NOW, firing=False)
    assert action == "fire"
    again, _value = decide("threshold", points=points, operator="gt", threshold=90, duration=300,
                           now=NOW, last_seen=NOW, firing=True)
    assert again == "noop"
    recovered, _value = decide("threshold", points=[(NOW, 10.0)], operator="gt", threshold=90, duration=0,
                               now=NOW, last_seen=NOW, firing=True)
    assert recovered == "resolve"
    assert is_silenced("r", "a", "c", [{
        "rule_id": None, "asset_id": None, "client_id": "c",
        "starts_at": NOW - timedelta(minutes=1), "ends_at": NOW + timedelta(minutes=1),
    }], NOW)


def test_channel_payloads_are_plain_cards():
    alert = type("A", (), {"title": "CPU high", "description": "Busy host", "severity": type("S", (), {"value": "critical"})()})()
    assert "CPU high" in teams_card(alert)["title"]
    assert "CPU high" in slack_message(alert)["text"]


def _asset():
    cid = uuid.uuid4()
    aid = uuid.uuid4()
    testing.owner_sql(
        "INSERT INTO clients (id, name, is_active, created_at, updated_at) VALUES ($1, $2, true, now(), now())",
        cid, "Metric " + cid.hex[:6],
    )
    testing.owner_sql(
        "INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at) "
        "VALUES ($1, $2, 'web-01', 'UNKNOWN', now(), now())",
        aid, cid,
    )
    return str(cid), str(aid)


def test_rule_fires_once_then_resolves_and_a_silence_skips_notify(client, monkeypatch):
    import asyncio

    from app.services import metric_worker

    cid, aid = _asset()
    created = client.post("/api/v1/alerts/metric-rules", headers=PA, json={
        "name": "CPU above 90", "scope": "asset", "client_id": cid, "asset_id": aid,
        "kind": "threshold", "metric": "cpu.used_pct", "operator": "gt", "threshold": 90,
        "duration_seconds": 300, "severity": "critical", "channels": ["webhook"],
        "webhook_url": "https://hooks.example.test/alert",
    })
    assert created.status_code == 201, created.text
    rule_id = created.json()["id"]
    sent = []

    async def fake_dispatch(*_args, **kwargs):
        sent.append(kwargs.get("webhook_url"))
        return {"webhook": True}

    monkeypatch.setattr(metric_worker, "dispatch_alert", fake_dispatch)
    points = [(NOW - timedelta(minutes=5), 95.0), (NOW, 96.0)]
    actions = asyncio.run(metric_worker.run_pass(NOW, samples={(rule_id, aid): {"": points}}, seen={aid: NOW}, notify=True))
    assert actions[0]["action"] == "fire"
    assert sent == ["https://hooks.example.test/alert"]
    again = asyncio.run(metric_worker.run_pass(NOW, samples={(rule_id, aid): {"": points}}, seen={aid: NOW}))
    assert again == []
    history = client.get("/api/v1/alerts/metric-states?state=firing", headers=PA)
    assert history.status_code == 200
    assert history.json()["states"][0]["hostname"] == "web-01"
    state_id = history.json()["states"][0]["id"]
    acked = client.post(f"/api/v1/alerts/metric-states/{state_id}/ack", headers=PA)
    assert acked.status_code == 200, acked.text
    resolved = asyncio.run(metric_worker.run_pass(
        NOW, samples={(rule_id, aid): {"": [(NOW, 10.0)]}}, seen={aid: NOW},
    ))
    assert resolved[0]["action"] == "resolve"
    silence = client.post("/api/v1/alerts/metric-silences", headers=PA, json={
        "client_id": cid, "starts_at": (NOW - timedelta(minutes=5)).isoformat(),
        "ends_at": (NOW + timedelta(hours=1)).isoformat(), "reason": "change window",
    })
    assert silence.status_code == 201, silence.text
    sent.clear()
    quiet = asyncio.run(metric_worker.run_pass(NOW, samples={(rule_id, aid): {"": points}}, seen={aid: NOW}))
    assert quiet[0]["quiet"] is True
    assert sent == []
    offline = client.post("/api/v1/alerts/metric-rules", headers=PA, json={
        "name": "Agent offline", "scope": "asset", "client_id": cid, "asset_id": aid,
        "kind": "offline", "metric": "agent.offline", "duration_seconds": 60,
        "severity": "warning", "channels": [],
    })
    assert offline.status_code == 201, offline.text
    late = asyncio.run(metric_worker.run_pass(
        NOW, samples={}, seen={aid: NOW - timedelta(minutes=10)}, notify=False,
    ))
    assert any(row["action"] == "fire" and row["rule_id"] == offline.json()["id"] for row in late)
    assert client.delete(f"/api/v1/alerts/metric-rules/{rule_id}", headers=PA).status_code == 204
    assert client.post("/api/v1/alerts/metric-rules", headers=PA, json={
        "name": "bad", "scope": "nope", "kind": "threshold", "metric": "cpu.used_pct", "threshold": 1, "duration_seconds": 1, "severity": "warning",
    }).status_code == 422
    stranger = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.post("/api/v1/alerts/metric-rules", headers=stranger, json={
        "name": "all", "scope": "all", "kind": "offline", "metric": "agent.offline", "duration_seconds": 60, "severity": "warning",
    }).status_code == 403
