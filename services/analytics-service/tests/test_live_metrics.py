"""Live samples, automatic resolution and rollups."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from services.shared import testing
from app.services.live_query import parse_range, retention_defaults

PA = testing.token("PLATFORM_ADMIN")
NOW = datetime.now(timezone.utc)


def _asset():
    cid = uuid.uuid4()
    aid = uuid.uuid4()
    testing.owner_sql(
        "INSERT INTO clients (id, name, is_active, created_at, updated_at) VALUES ($1, $2, true, now(), now())",
        cid, "Live " + cid.hex[:6],
    )
    testing.owner_sql(
        "INSERT INTO assets (id, tenant_id, hostname, status, created_at, updated_at) "
        "VALUES ($1, $2, 'aix-01', 'UNKNOWN', now(), now())",
        aid, cid,
    )
    testing.owner_sql(
        "INSERT INTO metric_asset_tenants (asset_id, client_id, updated_at) VALUES ($1, $2, now()) "
        "ON CONFLICT (asset_id) DO UPDATE SET client_id = EXCLUDED.client_id",
        aid, cid, db="baseline_metrics",
    )
    return str(cid), str(aid)


def test_range_presets_and_retention_defaults():
    start, end = parse_range(None, None, "15m")
    assert (end - start).total_seconds() == 15 * 60
    assert retention_defaults()["raw_days"] == 14
    with pytest.raises(ValueError):
        parse_range(NOW, NOW - timedelta(hours=1), None)


def test_series_uses_raw_for_a_short_range_and_rollups_for_a_long_one(client):
    _cid, aid = _asset()
    testing.owner_sql(
        "INSERT INTO live_samples (time, asset_id, metric, series_key, value, unit) VALUES ($1, $2, 'cpu.used_pct', '', 80, '%')",
        NOW - timedelta(minutes=5), uuid.UUID(aid), db="baseline_metrics",
    )
    testing.owner_sql(
        "INSERT INTO live_processes (time, asset_id, pid, name, cpu_pct, mem_pct, rss_bytes) "
        "VALUES ($1, $2, 10, 'sshd', 1.5, 0.2, 1000)",
        NOW - timedelta(minutes=5), uuid.UUID(aid), db="baseline_metrics",
    )
    short = client.get(f"/api/v1/live/assets/{aid}?preset=15m&metric=cpu.used_pct", headers=PA)
    assert short.status_code == 200, short.text
    body = short.json()
    assert body["resolution"] == "raw"
    assert body["series"]["cpu.used_pct"][""][0]["value"] == 80
    assert body["processes"][0]["name"] == "sshd"
    rolled = testing.owner_sql(
        "SELECT avg_value FROM live_samples_5m WHERE asset_id = $1",
        uuid.UUID(aid), db="baseline_metrics", fetch=True,
    )
    assert rolled and float(rolled[0]["avg_value"]) == 80
    mid = NOW - timedelta(days=3)
    week = client.get(
        f"/api/v1/live/assets/{aid}",
        headers=PA,
        params={"from": mid.isoformat(), "to": NOW.isoformat(), "metric": "cpu.used_pct"},
    )
    assert week.status_code == 200, week.text
    assert week.json()["resolution"] == "5m"
    old = NOW - timedelta(days=10)
    testing.owner_sql(
        "INSERT INTO live_samples (time, asset_id, metric, series_key, value, unit) VALUES ($1, $2, 'cpu.used_pct', '', 10, '%')",
        old, uuid.UUID(aid), db="baseline_metrics",
    )
    long = client.get(
        f"/api/v1/live/assets/{aid}",
        headers=PA,
        params={"from": old.isoformat(), "to": NOW.isoformat(), "metric": "cpu.used_pct"},
    )
    assert long.status_code == 200, long.text
    assert long.json()["resolution"] == "1h"
    fleet = client.get("/api/v1/live/fleet", headers=PA)
    assert fleet.status_code == 200
    row = [item for item in fleet.json()["assets"] if item["id"] == aid][0]
    assert row["hostname"] == "aix-01"
    assert row["cpu_pct"] == 80 or row["cpu_pct"] == 10
    missing = client.get(f"/api/v1/live/assets/{uuid.uuid4()}", headers=PA)
    assert missing.status_code == 404
