import io
import json
import tarfile
import time
import uuid

import pytest

from services.shared import testing

PA = testing.token("PLATFORM_ADMIN")


def seed_asset(cid, hostname=None):
    aid = uuid.uuid4()
    testing.owner_sql("INSERT INTO clients (id,name,is_active,created_at,updated_at) VALUES ($1,$2,true,now(),now()) "
                      "ON CONFLICT DO NOTHING", uuid.UUID(cid), "c-" + cid[:6])
    testing.owner_sql("INSERT INTO assets (id,tenant_id,hostname,machine_id,status,system_type,created_at,updated_at) "
                      "VALUES ($1,$2,$3,$3,'ONLINE','LINUX',now(),now())", aid, uuid.UUID(cid), hostname or "h-" + aid.hex[:6])
    return str(aid)


def bundle(mid, severity="critical", extra=None):
    payload = {"schema_version": "1.0", "machine_id": mid, "machine": {"hostname": mid, "id": mid, "os": "linux"},
               "summary": {"critical": 1, "warning": 1, "overall_status": severity},
               "findings": [{"type": "disk", "severity": severity, "message": "Disk / at 97%", "resource": "/"},
                            {"type": "memory", "severity": "warning", "message": "Memory at 85%"}],
               "categories": {"disk": {"status": severity, "metrics": {"root_used_pct": {
                   "value": 97, "unit": "%", "severity": severity, "threshold_warning": 80, "threshold_critical": 90}}},
                   "cpu": {"status": "healthy", "metrics": {"cpu_usage": {"value": 12, "unit": "%"}}}}}
    payload.update(extra or {})
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        b = json.dumps(payload).encode()
        ti = tarfile.TarInfo("report.json"); ti.size = len(b); t.addfile(ti, io.BytesIO(b))
    return f"{mid}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.tar.gz", buf.getvalue()


@pytest.fixture(scope="module")
def tenant():
    cid = str(uuid.uuid4())
    aid = seed_asset(cid)
    return cid, aid, testing.token("CLIENT_ADMIN", cid), testing.token("OPERATOR", cid), testing.token("READ_ONLY", cid)


def _upload(client, h, cid, aid, mid=None, **kw):
    name, data = bundle(mid or "m-" + uuid.uuid4().hex[:6], **kw)
    return client.post("/api/v1/upload/", headers=h, params={"client_id": cid, "asset_id": aid},
                       files={"file": (name, data, "application/gzip")})


def test_upload_analyze_and_browse(client, tenant, peers):
    cid, aid, ca, op, ro = tenant
    r = _upload(client, op, cid, aid)
    assert r.status_code == 201, r.text
    uid = r.json()["upload_id"]
    assert client.get(f"/api/v1/upload/status/{uid}", headers=ro).status_code == 200
    assert client.get(f"/api/v1/upload/status/{uuid.uuid4()}", headers=ro).status_code == 404
    for params in ({}, {"client_id": cid}, {"asset_id": aid}, {"status": "pending"}, {"filename": "m-"},
                   {"system_group_id": str(uuid.uuid4())}, {"business_unit_id": str(uuid.uuid4())}):
        assert client.get("/api/v1/upload/", headers=ro, params=params).status_code == 200, params
    r = client.post(f"/api/v1/analysis/upload/{uid}/analyze", headers=op)
    assert r.status_code in (200, 201, 202), r.text
    assert client.get(f"/api/v1/analysis/upload/{uid}/analysis", headers=ro).status_code == 200
    assert client.get(f"/api/v1/analysis/by-asset/{aid}", headers=ro).json()["total"] >= 1
    assert client.post(f"/api/v1/analysis/upload/{uid}/reanalyze", headers=op).status_code in (200, 202)
    assert client.get(f"/api/v1/upload/{uid}/download", headers=op).status_code == 200
    assert client.get(f"/api/v1/upload/{uid}/content", headers=op).status_code in (200, 415, 422)
    assert client.get(f"/api/v1/upload/{uid}/preview", headers=op).status_code in (200, 415, 422)
    assert client.post(f"/api/v1/upload/{uid}/process", headers=op).status_code in (200, 202, 409)
    r = client.post(f"/api/v1/analysis/by-asset/{aid}/reevaluate-thresholds", headers=testing.internal())
    assert r.status_code == 200, r.text
    assert client.post(f"/api/v1/analysis/by-asset/{aid}/reevaluate-thresholds", headers=op).status_code in (401, 403)
    # duplicate
    name, data = bundle("dup-1")
    assert client.post("/api/v1/upload/", headers=op, params={"client_id": cid}, files={"file": (name, data)}).status_code == 201
    assert client.post("/api/v1/upload/", headers=op, params={"client_id": cid}, files={"file": (name, data)}).status_code == 409
    # cross tenant: invisible
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get(f"/api/v1/upload/status/{uid}", headers=other).status_code in (403, 404)
    assert client.get("/api/v1/upload/", headers=other).json().get("total", 0) == 0
    assert client.get(f"/api/v1/analysis/by-asset/{aid}", headers=other).status_code in (403, 404)
    assert client.post(f"/api/v1/analysis/upload/{uid}/analyze", headers=other).status_code in (403, 404)
    # delete
    assert client.delete(f"/api/v1/upload/{uid}", headers=ro).status_code == 403
    assert client.delete(f"/api/v1/upload/{uid}", headers=ca).status_code in (200, 204)
    assert client.delete(f"/api/v1/upload/{uid}", headers=ca).status_code == 404


def test_upload_rules(client, tenant):
    cid, aid, ca, op, ro = tenant
    other_cid = str(uuid.uuid4())
    other_aid = seed_asset(other_cid)
    assert _upload(client, op, other_cid, None).status_code == 403
    assert _upload(client, op, cid, other_aid).status_code in (403, 404, 422)
    assert _upload(client, PA, cid, other_aid).status_code == 422
    assert _upload(client, op, cid, str(uuid.uuid4())).status_code == 404
    assert _upload(client, ro, cid, aid).status_code == 403
    assert _upload(client, testing.token("OPERATOR"), cid, aid).status_code == 403
    r = _upload(client, PA, None, aid)
    assert r.status_code == 201


def test_bulk_delete_by_asset_internal(client, tenant):
    cid, _, ca, op, ro = tenant
    aid = seed_asset(cid)
    assert _upload(client, op, cid, aid).status_code == 201
    assert client.delete(f"/api/v1/upload/by-asset/{aid}", headers=op).status_code in (401, 403)
    assert client.delete(f"/api/v1/upload/by-asset/{aid}", headers=testing.internal()).status_code in (200, 204)


def test_health(client):
    assert client.get("/health").status_code == 200


def _post_bytes(client, headers, cid, aid, name, data):
    return client.post(
        "/api/v1/upload/",
        headers=headers,
        params={"client_id": cid, "asset_id": aid},
        files={"file": (name, data, "application/octet-stream")},
    )


def test_preview_archive_raw_json_and_plain_text(client, tenant):
    """View works for collector archives and for raw output files."""
    cid, aid, _ca, op, _ro = tenant
    diagnostic = {
        "schema_version": "1.0",
        "machine": {"hostname": "aix-lab-01", "id": "adc", "os": "aix"},
        "summary": {"overall_status": "healthy"},
    }
    snap = (
        "##### [C01] uname -a\n"
        "AIX aix-lab-01 1 7 00AABBCCDDEE\n"
        "##### [C13] oslevel -s\n"
        "7200-05-03-2148\n"
    )
    large = snap * ((600 * 1024) // len(snap) + 1)
    assert len(large.encode()) >= 600 * 1024

    def archive(name, payload):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            body = json.dumps(payload).encode()
            info = tarfile.TarInfo("report.json")
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
        return name, buf.getvalue(), "json", payload

    tgz_payload = dict(diagnostic, machine={**diagnostic["machine"], "hostname": "tgz-host"})
    cases = [
        archive("aix-lab-01-20250422T120000Z.tar.gz", diagnostic),
        archive("collector.tgz", tgz_payload),
        ("report.json", json.dumps({"schema_version": "1.0", "machine": {"hostname": "json-host"}}).encode(),
         "json", {"schema_version": "1.0", "machine": {"hostname": "json-host"}}),
        ("aix-snapit.aix-lab-01_22-04-2025 copy", large.encode(), "text", large),
        ("appendix-a.txt", b"##### [C01] prtconf\nCPU Type: PowerPC\n", "text", "##### [C01] prtconf\nCPU Type: PowerPC\n"),
        ("snap.log", b"##### [V01] errpt\nIDENTIFIER TIMESTAMP\n", "text", "##### [V01] errpt\nIDENTIFIER TIMESTAMP\n"),
        ("snap.out", b"raw command output\n", "text", "raw command output\n"),
        ("mislabeled.tar.gz", b"##### [C01] uname\nAIX host\n", "text", "##### [C01] uname\nAIX host\n"),
    ]
    for name, data, fmt, expected in cases:
        uploaded = _post_bytes(client, op, cid, aid, name, data)
        assert uploaded.status_code == 201, (name, uploaded.text)
        uid = uploaded.json()["upload_id"]
        preview = client.get(f"/api/v1/upload/{uid}/preview", headers=op)
        assert preview.status_code == 200, (name, preview.text)
        body = preview.json()
        assert body["format"] == fmt, name
        assert body["content"] == expected, name
        assert "not a gzip file" not in preview.text

    empty = io.BytesIO()
    with tarfile.open(fileobj=empty, mode="w:gz") as tar:
        body = b"plain note"
        info = tarfile.TarInfo("note.txt")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    uploaded = _post_bytes(client, op, cid, aid, "empty-json.tar.gz", empty.getvalue())
    assert uploaded.status_code == 201, uploaded.text
    failed = client.get(f"/api/v1/upload/{uploaded.json()['upload_id']}/preview", headers=op)
    assert failed.status_code == 422
    assert "Could not extract JSON from archive" in failed.json()["detail"]
    assert "not a gzip file" not in failed.json()["detail"]


def test_upload_limits_endpoint(client):
    from services.shared import testing as t

    r = client.get("/api/v1/upload/limits", headers=t.token("OPERATOR", str(__import__("uuid").uuid4())))
    assert r.status_code == 200
    body = r.json()
    assert body["max_upload_size_mb"] == 500 and ".tar.gz" in body["diagnostic_extensions"]
    assert client.get("/api/v1/upload/limits").status_code == 401
