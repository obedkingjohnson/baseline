"""analytics-service: scores, rules, thresholds, trends, evaluation, baselines."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from services.shared import testing

PA = testing.token("PLATFORM_ADMIN")
I = testing.internal()


@pytest.fixture(scope="module")
def tenant():
    cid, aid = uuid.uuid4(), uuid.uuid4()
    testing.owner_sql("INSERT INTO clients (id,name,is_active,created_at,updated_at) VALUES ($1,'A',true,now(),now())", cid)
    testing.owner_sql("INSERT INTO assets (id,tenant_id,hostname,status,created_at,updated_at) VALUES ($1,$2,'h1','ONLINE',now(),now())", aid, cid)
    c = str(cid)
    return c, str(aid), testing.token("CLIENT_ADMIN", c), testing.token("OPERATOR", c), testing.token("READ_ONLY", c)


def test_rules_thresholds_evaluate(client, tenant):
    cid, aid, ca, op, ro = tenant
    rule = {"client_id": cid, "metric_name": "cpu", "warning_threshold": 70, "critical_threshold": 90, "weight": 0.3}
    r = client.post("/api/v1/health/rules", headers=op, json=rule)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert client.post("/api/v1/health/rules", headers=ro, json=rule).status_code == 403
    assert client.post("/api/v1/health/rules", headers=op, json={**rule, "client_id": str(uuid.uuid4())}).status_code == 403
    assert client.get("/api/v1/health/rules", headers=ro, params={"client_id": cid}).json()["total"] >= 1
    assert client.get("/api/v1/health/rules", headers=ro, params={"client_id": cid, "metric_name": "cpu", "is_active": True}).status_code == 200
    assert client.patch(f"/api/v1/health/rules/{rid}", headers=op, json={"weight": 0.5}).json()["weight"] == 0.5
    assert client.patch(f"/api/v1/health/rules/{uuid.uuid4()}", headers=op, json={"weight": 0.5}).status_code == 404
    th = [{"client_id": cid, "metric_name": m, "warning_threshold": 60, "critical_threshold": 85, "weight": 0.2, "is_active": True}
          for m in ("cpu", "memory", "disk")]
    assert client.put("/api/v1/health/thresholds", headers=op, json=th).status_code == 200
    assert client.put("/api/v1/health/thresholds", headers=op, json=[{**th[0], "client_id": str(uuid.uuid4())}]).status_code == 403
    assert client.get("/api/v1/health/thresholds", headers=ro, params={"client_id": cid}).status_code == 200
    r = client.post("/api/v1/health/evaluate", headers=op, params={"client_id": cid, "persist": True},
                    json={"asset_id": aid, "raw_data": {"cpu": 95, "memory": 50, "disk": 70, "network": 10}})
    assert r.status_code == 200, r.text
    assert client.post("/api/v1/health/evaluate", headers=op, params={"client_id": cid},
                       json={"asset_id": aid, "raw_data": {"cpu": 10}}).status_code == 200
    assert client.get(f"/api/v1/health/assets/{aid}", headers=ro).status_code == 200
    assert client.get(f"/api/v1/health/assets/{uuid.uuid4()}", headers=ro).status_code in (403, 404)
    for params in ({}, {"client_id": cid}, {"asset_id": aid}, {"min_score": 1}):
        assert client.get("/api/v1/health/scores", headers=ro, params=params).status_code == 200
    assert client.get("/api/v1/health/scores/aggregate", headers=ro, params={"client_id": cid}).status_code in (200, 422)
    assert client.get("/api/v1/health/scores/aggregate", headers=PA, params={"client_id": cid}).status_code in (200, 422)
    now = datetime.now(timezone.utc)
    for g in ("hour", "day"):
        r = client.get("/api/v1/health/trends", headers=ro, params={"asset_id": aid, "metric": "cpu", "granularity": g,
                       "start": (now - timedelta(days=1)).isoformat(), "end": (now + timedelta(hours=1)).isoformat()})
        assert r.status_code in (200, 422), r.text
    assert client.post("/api/v1/health/recalculate", headers=op, params={"asset_id": aid}).status_code in (202, 200)
    assert client.post("/api/v1/health/recalculate", headers=op, params={"client_id": cid}).status_code in (202, 200)
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get("/api/v1/health/rules", headers=other, params={"client_id": cid}).status_code == 403
    assert client.patch(f"/api/v1/health/rules/{rid}", headers=other, json={"weight": 0.1}).status_code in (403, 404)
    assert client.delete(f"/api/v1/health/rules/{rid}", headers=op).status_code == 403
    assert client.delete(f"/api/v1/health/rules/{rid}", headers=ca).status_code == 204
    assert client.delete(f"/api/v1/health/rules/{rid}", headers=ca).status_code in (204, 404)


def test_baselines_and_anomalies(client, tenant):
    cid, aid, ca, op, ro = tenant
    now = datetime.now(timezone.utc)
    readings = [{"metric_name": "disk.root_used_pct", "value": 50 + (i % 3), "unit": "%",
                 "time": (now - timedelta(hours=48 - i)).isoformat()} for i in range(30)]
    readings += [{"metric_name": "cpu.flat", "value": 4.0, "time": (now - timedelta(hours=40 - i)).isoformat()} for i in range(10)]
    assert client.post("/api/v1/health/internal/readings", headers=op, json={"asset_id": aid, "readings": readings}).status_code in (401, 403)
    r = client.post("/api/v1/health/internal/readings", headers=I, json={"asset_id": aid, "readings": readings})
    assert r.status_code == 200 and r.json()["stored"] == 40
    assert client.get(f"/api/v1/health/assets/{aid}/baselines", headers=ro).json()["items"] == []
    assert client.post(f"/api/v1/health/assets/{aid}/baselines", headers=ro).status_code == 403
    r = client.post(f"/api/v1/health/assets/{aid}/baselines", headers=op, params={"window_days": 7})
    assert r.status_code == 200, r.text
    b = {x["metric_name"]: x for x in r.json()["items"]}
    assert 50 <= b["disk.root_used_pct"]["mean"] <= 52 and b["disk.root_used_pct"]["sample_count"] == 30
    assert b["cpu.flat"]["stddev"] == 0
    spikes = [{"metric_name": "disk.root_used_pct", "value": 97, "time": (now - timedelta(minutes=5)).isoformat()},
              {"metric_name": "cpu.flat", "value": 9, "time": (now - timedelta(minutes=4)).isoformat()},
              {"metric_name": "disk.root_used_pct", "value": 51, "time": (now - timedelta(minutes=3)).isoformat()}]
    client.post("/api/v1/health/internal/readings", headers=I, json={"asset_id": aid, "readings": spikes})
    r = client.get(f"/api/v1/health/assets/{aid}/anomalies", headers=ro, params={"hours": 1})
    items = r.json()["items"]
    assert {x["metric_name"] for x in items} == {"disk.root_used_pct", "cpu.flat"}
    assert all(x["direction"] == "above" for x in items)
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    for verb, path in (("get", "baselines"), ("post", "baselines"), ("get", "anomalies")):
        assert getattr(client, verb)(f"/api/v1/health/assets/{aid}/{path}", headers=other).status_code in (403, 404)


def test_health_endpoint(client):
    assert client.get("/health").status_code == 200 or client.get("/healthz").status_code == 200
