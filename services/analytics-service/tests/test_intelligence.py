"""Seasonal anomalies, disk forecast, and the rule-based explanation."""

import uuid
from datetime import datetime, timedelta, timezone

from services.shared import testing
from app.services.intelligence import days_until_full, explain, find_anomalies

PA = testing.token("PLATFORM_ADMIN")


def test_anomaly_and_forecast_and_rules():
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    repeated = []
    for week in range(3):
        moment = start + timedelta(weeks=week)
        repeated.append((moment, 10.0))
    repeated.append((start + timedelta(weeks=3), 90.0))
    found = find_anomalies(repeated, sensitivity=1.0)
    assert found[-1]["value"] == 90.0
    growing = [(start + timedelta(days=index), 50 + index * 5) for index in range(5)]
    remaining = days_until_full(growing)
    assert remaining is not None and remaining > 0
    assert days_until_full([(start, 10.0), (start + timedelta(days=1), 9.0)]) is None
    text = explain("cpu.used_pct", value=95)
    assert text["source"] == "rules"
    assert "CPU" in text["text"]
    assert "95.0" in text["text"]


def test_asset_intelligence_route_reads_live_samples(client):
    cid, aid = uuid.uuid4(), uuid.uuid4()
    testing.owner_sql(
        "INSERT INTO clients (id, name, is_active, created_at, updated_at) VALUES ($1, $2, true, now(), now())",
        cid, "Intel " + cid.hex[:6],
    )
    testing.owner_sql(
        "INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at) "
        "VALUES ($1, $2, 'intel-01', 'UNKNOWN', now(), now())",
        aid, cid,
    )
    testing.owner_sql(
        "INSERT INTO metric_asset_tenants (asset_id, client_id, updated_at) VALUES ($1, $2, now()) "
        "ON CONFLICT (asset_id) DO UPDATE SET client_id = EXCLUDED.client_id",
        aid, cid, db="baseline_metrics",
    )
    now = datetime.now(timezone.utc)
    for day in range(4):
        moment = now - timedelta(days=4 - day)
        testing.owner_sql(
            "INSERT INTO live_samples (time, asset_id, metric, series_key, value, unit) "
            "VALUES ($1, $2, 'disk.used_pct', '', $3, '%')",
            moment, aid, 60.0 + day * 5, db="baseline_metrics",
        )
    body = client.get(f"/api/v1/live/intelligence/assets/{aid}?metric=disk.used_pct", headers=PA)
    assert body.status_code == 200, body.text
    data = body.json()
    assert data["metric"] == "disk.used_pct"
    assert data["forecast_days"] is not None and data["forecast_days"] > 0
    assert data["explanation"]["source"] == "rules"
    missing = client.get(f"/api/v1/live/intelligence/assets/{uuid.uuid4()}", headers=PA)
    assert missing.status_code == 404
