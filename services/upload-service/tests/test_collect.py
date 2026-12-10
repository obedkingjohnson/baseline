"""Enrolment and both automatic collection paths."""

import io
import json
import logging
import secrets
import uuid
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from services.shared import testing
from services.shared.collection import hash_secret
from services.shared.testing import FakeMinio

@pytest.fixture(autouse=True)
def _clear_generated_analyses():
    """Historical rescore tests count every stored analysis. Do not leave extras."""
    yield
    testing.owner_sql("DELETE FROM output_file_analyses")
    testing.owner_sql("DELETE FROM upload_records")


REPORT = {
    "schema_version": "2",
    "machine_id": "box-1",
    "machine": {"hostname": "box-1", "os": "linux", "id": "box-1"},
    "summary": {"overall_status": "healthy"},
    "categories": {"cpu": {"metrics": {"used_pct": {"value": 12, "unit": "%"}}}},
    "findings": [],
}


def _client(mode="off"):
    cid = uuid.uuid4()
    testing.owner_sql(
        "INSERT INTO clients (id, name, is_active, created_at, updated_at) VALUES ($1,$2,true,now(),now())",
        cid, "c-" + cid.hex[:6],
    )
    testing.owner_sql(
        "INSERT INTO collection_client_settings (client_id, default_mode) VALUES ($1,$2)",
        cid, mode,
    )
    raw = "bl_enr_" + secrets.token_urlsafe(24)
    testing.owner_sql(
        "INSERT INTO enrolment_tokens (id, client_id, prefix, token_hash, created_at) VALUES ($1,$2,$3,$4,now())",
        uuid.uuid4(), cid, raw[:12], hash_secret(raw),
    )
    return str(cid), raw


def _enrol(client, token, mode="scheduled", hostname="box-1", machine="box-1"):
    return client.post("/api/v1/collect/enrol", headers={"X-Enrolment-Token": token}, json={
        "hostname": hostname, "machine_id": machine, "mode": mode, "os": "linux", "agent_version": "1.0.0",
    })


def _live_tables():
    testing.owner_sql("""
        CREATE TABLE IF NOT EXISTS metric_asset_tenants (
            asset_id uuid PRIMARY KEY, client_id uuid, updated_at timestamptz NOT NULL
        )
    """, db="baseline_metrics")
    testing.owner_sql("""
        CREATE TABLE IF NOT EXISTS live_samples (
            time timestamptz NOT NULL, asset_id uuid NOT NULL, metric varchar(128) NOT NULL,
            series_key varchar(160) NOT NULL DEFAULT '', value double precision NOT NULL, unit varchar(32),
            PRIMARY KEY (time, asset_id, metric, series_key)
        )
    """, db="baseline_metrics")
    testing.owner_sql("""
        CREATE TABLE IF NOT EXISTS live_processes (
            time timestamptz NOT NULL, asset_id uuid NOT NULL, pid integer NOT NULL,
            name varchar(128) NOT NULL, cpu_pct double precision, mem_pct double precision, rss_bytes double precision,
            PRIMARY KEY (time, asset_id, pid, name)
        )
    """, db="baseline_metrics")
    from services.shared.live_schema import FUNCTIONS, WRITE_FUNCTIONS, split_sql
    for statement in split_sql(FUNCTIONS + WRITE_FUNCTIONS):
        testing.owner_sql(statement, db="baseline_metrics")
    testing.owner_sql("GRANT CONNECT ON DATABASE baseline_metrics TO baseline_app", db="baseline_metrics")
    testing.owner_sql("GRANT USAGE ON SCHEMA public TO baseline_app", db="baseline_metrics")
    # Ingest reaches the live tables only through the write functions.
    testing.owner_sql("REVOKE ALL ON live_samples, live_processes FROM baseline_app", db="baseline_metrics")
    testing.owner_sql(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON metric_asset_tenants TO baseline_app",
        db="baseline_metrics",
    )


def test_live_batch_is_rejected_until_monitoring_is_enabled(client):
    import gzip
    cid, token = _client("always_on")
    testing.owner_sql(
        "UPDATE collection_client_settings SET live_enabled = false WHERE client_id = $1", uuid.UUID(cid),
    )
    enrolled = _enrol(client, token, mode="always_on", hostname="live-1", machine="live-1")
    assert enrolled.status_code == 201, enrolled.text
    assert enrolled.json()["live_enabled"] is False
    credential = enrolled.json()["credential"]
    _live_tables()
    body = gzip.compress(json.dumps({"samples": [{
        "time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metrics": [{"name": "cpu.used_pct", "value": 12.5, "unit": "%", "series": ""}],
        "processes": [{"name": "init", "pid": 1, "cpu_pct": 0.1, "mem_pct": 0.1, "rss_bytes": 10}],
    }]}).encode())
    denied = client.post("/api/v1/collect/live", headers={"X-Asset-Credential": credential, "Content-Encoding": "gzip"}, content=body)
    assert denied.status_code == 200, denied.text
    assert denied.json()["stored"] == 0
    assert denied.json()["live_enabled"] is False
    testing.owner_sql("UPDATE collection_client_settings SET live_enabled = true, live_interval_seconds = 15 WHERE client_id = $1", uuid.UUID(cid))
    accepted = client.post("/api/v1/collect/live", headers={"X-Asset-Credential": credential, "Content-Encoding": "gzip"}, content=body)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["stored"] == 1
    assert accepted.json()["live_enabled"] is True
    assert accepted.json()["live_interval_seconds"] == 15
    rows = testing.owner_sql(
        "SELECT value FROM live_samples WHERE asset_id = $1", uuid.UUID(enrolled.json()["asset_id"]),
        db="baseline_metrics", fetch=True,
    )
    assert rows[0]["value"] == 12.5


def test_live_body_rejects_a_bad_gzip_and_an_empty_batch():
    from app.services.live_ingest import decode_live_body
    from app.services.collect_ingest import CollectError
    with pytest.raises(CollectError):
        decode_live_body(b"\x1f\x8bnot-gzip", "gzip")
    with pytest.raises(CollectError):
        decode_live_body(json.dumps({"samples": []}).encode(), None)


def test_scheduled_enrol_and_report_are_graded(client):
    _cid, token = _client("scheduled")
    enrolled = _enrol(client, token)
    assert enrolled.status_code == 201, enrolled.text
    credential = enrolled.json()["credential"]
    assert credential.startswith("bl_ast_")
    stored = testing.owner_sql(
        "SELECT credential_hash FROM asset_agents WHERE asset_id=$1",
        uuid.UUID(enrolled.json()["asset_id"]), fetch=True,
    )
    assert stored[0]["credential_hash"] == hash_secret(credential)
    report = client.post(
        "/api/v1/collect/report",
        headers={"X-Asset-Credential": credential},
        files={"file": ("box-1-20261205T170000Z.json", io.BytesIO(json.dumps(REPORT).encode()), "application/json")},
    )
    assert report.status_code == 200, report.text
    assert report.json()["status"] == "completed"
    rows = testing.owner_sql(
        "SELECT status FROM output_file_analyses WHERE asset_id=$1",
        uuid.UUID(enrolled.json()["asset_id"]), fetch=True,
    )
    assert rows and rows[0]["status"] == "completed"


def test_off_rejects_automation_even_with_a_valid_token(client):
    _cid, token = _client("off")
    rejected = _enrol(client, token, hostname="nope", machine="nope-1")
    assert rejected.status_code == 403, rejected.text
    cid, token = _client("scheduled")
    asset = uuid.uuid4()
    testing.owner_sql(
        "INSERT INTO assets (id, tenant_id, hostname, machine_id, status, created_at, updated_at) "
        "VALUES ($1,$2,'held','held-1','UNKNOWN',now(),now())",
        asset, uuid.UUID(cid),
    )
    testing.owner_sql(
        "INSERT INTO asset_collection_settings (asset_id, client_id, mode) VALUES ($1,$2,'off')",
        asset, uuid.UUID(cid),
    )
    blocked = _enrol(client, token, hostname="held", machine="held-1")
    assert blocked.status_code == 403, blocked.text


def test_asset_override_allows_enrol_when_the_client_is_off(client):
    cid, token = _client("off")
    asset = uuid.uuid4()
    testing.owner_sql(
        "INSERT INTO assets (id, tenant_id, hostname, machine_id, status, created_at, updated_at) "
        "VALUES ($1,$2,'solo','solo-1','UNKNOWN',now(),now())",
        asset, uuid.UUID(cid),
    )
    testing.owner_sql(
        "INSERT INTO asset_collection_settings (asset_id, client_id, mode) VALUES ($1,$2,'always_on')",
        asset, uuid.UUID(cid),
    )
    enrolled = _enrol(client, token, mode="always_on", hostname="solo", machine="solo-1")
    assert enrolled.status_code == 201, enrolled.text
    assert enrolled.json()["asset_id"] == str(asset)


def test_revoked_credential_and_token_are_rejected(client):
    _cid, token = _client("scheduled")
    enrolled = _enrol(client, token, hostname="rev", machine="rev-1")
    credential = enrolled.json()["credential"]
    testing.owner_sql(
        "UPDATE enrolment_tokens SET revoked_at=now() WHERE token_hash=$1", hash_secret(token),
    )
    assert _enrol(client, token, hostname="rev-2", machine="rev-2").status_code == 401
    testing.owner_sql(
        "UPDATE asset_agents SET revoked_at=now() WHERE credential_hash=$1", hash_secret(credential),
    )
    denied = client.post(
        "/api/v1/collect/report",
        headers={"X-Asset-Credential": credential, "Content-Type": "application/json"},
        content=b"{}",
    )
    assert denied.status_code == 401


def test_metrics_are_stored_and_graded_on_a_cadence(client):
    cid, token = _client("always_on")
    testing.owner_sql(
        "UPDATE collection_client_settings SET grade_every_seconds=3600 WHERE client_id=$1", uuid.UUID(cid),
    )
    enrolled = _enrol(client, token, mode="always_on", hostname="agent", machine="agent-1")
    assert enrolled.status_code == 201, enrolled.text
    credential = enrolled.json()["credential"]
    aid = enrolled.json()["asset_id"]
    # Samples older than a day are deleted on ingest, so the timestamp has to stay inside that window.
    sample_time = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {"version": "1.0.0", "heartbeat": True, "points": [
        {"name": "cpu.used_pct", "value": 10, "unit": "%", "time": sample_time},
        {"name": "mem.used_pct", "value": 40, "unit": "%", "time": sample_time},
    ]}
    first = client.post("/api/v1/collect/metrics", headers={"X-Asset-Credential": credential}, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["stored"] == 2
    assert first.json()["graded"] is True
    second = client.post("/api/v1/collect/metrics", headers={"X-Asset-Credential": credential}, json=body)
    assert second.status_code == 200, second.text
    assert second.json()["graded"] is False
    analyses = testing.owner_sql(
        "SELECT count(*) AS n FROM output_file_analyses WHERE asset_id=$1", uuid.UUID(aid), fetch=True,
    )
    assert analyses[0]["n"] == 1
    samples = testing.owner_sql(
        "SELECT count(*) AS n FROM collection_samples WHERE asset_id=$1", uuid.UUID(aid), fetch=True,
    )
    assert samples[0]["n"] == 4
    testing.owner_sql(
        "UPDATE asset_agents SET last_graded_at = now() - interval '2 hours' WHERE asset_id=$1", uuid.UUID(aid),
    )
    third = client.post("/api/v1/collect/metrics", headers={"X-Asset-Credential": credential}, json=body)
    assert third.json()["graded"] is True


def test_rate_limit_and_tokens_are_not_logged(client, caplog):
    _cid, token = _client("scheduled")
    from app.config import settings
    settings.collection_enrol_per_minute = 2
    import redis
    cache = redis.Redis.from_url(__import__("os").environ["TEST_REDIS_URL"])
    for key in cache.scan_iter("collect:enrol:*"):
        cache.delete(key)
    caplog.set_level(logging.INFO, logger="baseline.collect")
    try:
        assert _enrol(client, token, hostname="r1", machine="r1").status_code == 201
        assert _enrol(client, token, hostname="r2", machine="r2").status_code == 201
        limited = _enrol(client, token, hostname="r3", machine="r3")
        assert limited.status_code == 429, limited.text
    finally:
        settings.collection_enrol_per_minute = 30
    assert token not in caplog.text


def test_install_returns_503_when_the_agent_file_is_missing(client, monkeypatch):
    _cid, token = _client("scheduled")

    def _missing() -> bytes:
        raise FileNotFoundError("baseline-agent.py is not installed on this server")

    monkeypatch.setattr("app.services.install_scripts.agent_bytes", _missing)
    missing = client.get("/api/v1/collect/install/linux?mode=scheduled", headers={"X-Enrolment-Token": token})
    assert missing.status_code == 503
    assert missing.json()["detail"] == "The agent file is missing on the server."


def test_install_script_requires_https_shape_and_an_enabled_mode(client):
    _cid, token = _client("scheduled")
    denied = client.get("/api/v1/collect/install/linux?mode=always_on", headers={"X-Enrolment-Token": token})
    assert denied.status_code == 403
    script = client.get("/api/v1/collect/install/linux?mode=scheduled", headers={"X-Enrolment-Token": token})
    assert script.status_code == 200, script.text
    assert "systemd" in script.text
    assert token in script.text
    assert "baseline-agent.py" in script.text
    removed = client.get("/api/v1/collect/uninstall/linux")
    assert removed.status_code == 200
    assert token not in removed.text


def test_package_download_uses_the_script_repository(client):
    cid, token = _client("scheduled")
    enrolled = _enrol(client, token, hostname="pkg", machine="pkg-1")
    credential = enrolled.json()["credential"]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("run.sh", "#!/bin/sh\necho hi\n")
    FakeMinio.objects[("scripts", "pkg/v1/run.zip")] = buffer.getvalue()
    testing.owner_sql(
        "INSERT INTO scripts (id, client_id, name, version, system_type, minio_path, is_active, created_at, updated_at) "
        "VALUES ($1,$2,'linux-check','1.0.0','linux',$3,true,now(),now())",
        uuid.uuid4(), uuid.UUID(cid), "scripts/pkg/v1/run.zip",
    )
    package = client.get("/api/v1/collect/package?os=linux", headers={"X-Asset-Credential": credential})
    assert package.status_code == 200, package.text
    assert package.content[:2] == b"PK"
