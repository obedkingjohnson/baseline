"""API coverage for core-service: clients, hierarchy, assets, scripts,
system types and settings, run as baseline_app under RLS."""
import io
import uuid
from unittest import mock

import pytest

from services.shared import testing

PA = testing.token("PLATFORM_ADMIN")
ST = {"system_type": "windows"}


@pytest.fixture(scope="module")
def tenant(client):
    r = client.post("/api/v1/clients/", headers=PA, json={
        "name": "Acme " + uuid.uuid4().hex[:6], "industry": "Tech", "contact_email": "a@example.com"})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    return cid, testing.token("CLIENT_ADMIN", cid), testing.token("OPERATOR", cid), testing.token("READ_ONLY", cid)


def test_client_crud_and_hierarchy(client, tenant):
    cid, ca, op, ro = tenant
    assert client.get("/api/v1/clients/", headers=PA).json()["total"] >= 1
    assert client.get("/api/v1/clients/", headers=PA, params={"include_inactive": True, "tenant_id": cid}).status_code == 200
    assert client.get("/api/v1/clients/", headers=ca).json()["total"] == 1
    assert client.get(f"/api/v1/clients/{cid}", headers=ca).status_code == 200
    assert client.get(f"/api/v1/clients/{uuid.uuid4()}", headers=PA).status_code == 404
    assert client.put(f"/api/v1/clients/{cid}", headers=PA, json={"industry": "Finance"}).json()["industry"] == "Finance"
    assert client.put(f"/api/v1/clients/{uuid.uuid4()}", headers=PA, json={"industry": "x"}).status_code == 404
    assert client.post("/api/v1/clients/", headers=ca, json={"name": "nope"}).status_code == 403
    # business units and system groups
    r = client.post(f"/api/v1/clients/{cid}/business-units", headers=ca, json={"name": "BU1"})
    assert r.status_code == 201, r.text
    bu = r.json()["id"]
    assert client.get(f"/api/v1/clients/{cid}/business-units", headers=ro).json()
    assert client.put(f"/api/v1/clients/{cid}/business-units/{bu}", headers=ca, json={"description": "d"}).status_code == 200
    assert client.put(f"/api/v1/clients/{cid}/business-units/{uuid.uuid4()}", headers=ca, json={"description": "d"}).status_code == 404
    r = client.post(f"/api/v1/clients/{cid}/system-groups", headers=ca,
                    json={"name": "SG1", "business_unit_id": bu, "system_type": "windows"})
    assert r.status_code == 201, r.text
    sg = r.json()["id"]
    assert client.get(f"/api/v1/clients/{cid}/system-groups", headers=ro).json()
    assert client.put(f"/api/v1/clients/{cid}/system-groups/{sg}", headers=ca, json={"name": "SG2"}).status_code == 200
    assert client.put(f"/api/v1/clients/{cid}/system-groups/{uuid.uuid4()}", headers=ca, json={"name": "x"}).status_code == 404
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get(f"/api/v1/clients/{cid}/business-units", headers=other).status_code == 403
    assert client.delete(f"/api/v1/clients/{cid}/system-groups/{sg}", headers=ca).status_code == 204
    assert client.delete(f"/api/v1/clients/{cid}/system-groups/{sg}", headers=ca).status_code == 404
    assert client.delete(f"/api/v1/clients/{cid}/business-units/{bu}", headers=ca).status_code == 204
    assert client.delete(f"/api/v1/clients/{cid}/business-units/{bu}", headers=ca).status_code == 404
    # soft delete a throwaway client
    t = client.post("/api/v1/clients/", headers=PA, json={"name": "Tmp " + uuid.uuid4().hex[:6]}).json()["id"]
    assert client.delete(f"/api/v1/clients/{t}", headers=PA).status_code in (200, 204)
    assert client.delete(f"/api/v1/clients/{uuid.uuid4()}", headers=PA).status_code == 404


def test_asset_crud_bulk_health(client, tenant):
    cid, ca, op, ro = tenant
    r = client.post("/api/v1/assets/", headers=op, json={
        "hostname": "web-01", "os_version": "Windows Server 2022", "system_type": "windows",
        "cpu_cores": 4, "memory_gb": 8, "status": "online", "health_score": 90})
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    assert r.json()["tenant_id"] == cid
    r = client.post("/api/v1/assets/", headers=PA, json={"hostname": "x"})  # platform admin must pick a tenant
    assert r.status_code == 422
    a2 = client.post("/api/v1/assets/", headers=PA, json={"hostname": "db-01", "tenant_id": cid}).json()["id"]
    for params in ({}, {"status": "online"}, {"system_type": "windows"}, {"search": "web"},
                   {"health_score_min": 10, "health_score_max": 100}, {"os_version": "Windows"},
                   {"client_id": cid}, {"system_group_id": str(uuid.uuid4())}, {"page": 1, "page_size": 1}):
        assert client.get("/api/v1/assets/", headers=ro, params=params).status_code == 200, params
    assert client.get("/api/v1/assets/", headers=PA, params={"client_id": cid}).json()["total"] >= 2
    assert client.get(f"/api/v1/assets/{aid}", headers=ro).status_code == 200
    assert client.get(f"/api/v1/assets/{uuid.uuid4()}", headers=ro).status_code == 404
    assert client.put(f"/api/v1/assets/{aid}", headers=op, json={"os_version": "2025"}).json()["os_version"] == "2025"
    assert client.put(f"/api/v1/assets/{uuid.uuid4()}", headers=op, json={"os_version": "x"}).status_code == 404
    assert client.post("/api/v1/assets/", headers=ro, json={"hostname": "no"}).status_code == 403
    with testing.fake_http(lambda req: (200, {"asset_id": aid, "health_score": 80, "cpu_health": 90})):
        assert client.get(f"/api/v1/assets/{aid}/health", headers=ro).status_code == 200
    with testing.fake_http(lambda req: (500, {})):
        assert client.get(f"/api/v1/assets/{aid}/health", headers=ro).status_code in (200, 502)
    # Another tenant cannot see it (RLS returns nothing).
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get(f"/api/v1/assets/{aid}", headers=other).status_code in (403, 404)
    assert client.get("/api/v1/assets/", headers=other).json()["total"] == 0
    r = client.post("/api/v1/assets/bulk", headers=ca, json={"operation": "update_status", "asset_ids": [aid, a2], "status": "maintenance"})
    assert r.status_code == 200, r.text
    assert client.post("/api/v1/assets/bulk", headers=ca, json={"operation": "update_status", "asset_ids": [aid]}).status_code in (400, 422)
    with testing.fake_http(lambda req: (204, b"")):
        assert client.delete(f"/api/v1/assets/{aid}", headers=ca).status_code == 204
        r = client.post("/api/v1/assets/bulk", headers=ca, json={"operation": "delete", "asset_ids": [a2, str(uuid.uuid4())]})
        assert r.status_code == 200
    assert client.delete(f"/api/v1/assets/{uuid.uuid4()}", headers=ca).status_code == 404
    a3 = client.post("/api/v1/assets/", headers=op, json={"hostname": "app-01"}).json()["id"]
    with testing.fake_http(lambda req: (500, {})):
        assert client.delete(f"/api/v1/assets/{a3}", headers=ca).status_code == 502
    with mock.patch("httpx.AsyncClient.send", side_effect=RuntimeError("down")):
        assert client.delete(f"/api/v1/assets/{a3}", headers=ca).status_code == 502


def test_scripts(client, tenant):
    cid, ca, op, ro = tenant
    fake = testing.FakeMinio()
    with mock.patch("app.routers.scripts.get_minio_client", return_value=fake):
        r = client.post("/api/v1/scripts/", headers=op, params={"name": "collect", "system_type": "windows", "client_id": cid},
                        files={"file": ("collect.ps1", io.BytesIO(b"Write-Host hi"), "text/plain")})
        assert r.status_code == 201, r.text
        sid = r.json()["id"]
        r = client.post("/api/v1/scripts/", headers=op, params={"name": "bad"},
                        files={"file": ("x.exe", io.BytesIO(b"MZ"), "application/octet-stream")})
        assert r.status_code in (400, 415, 422)
        for params in ({}, {"system_type": "windows"}, {"is_active": True}, {"client_id": cid}):
            assert client.get("/api/v1/scripts/", headers=ro, params=params).status_code == 200
        assert client.get(f"/api/v1/scripts/{sid}", headers=ro).status_code == 200
        assert client.get(f"/api/v1/scripts/{uuid.uuid4()}", headers=ro).status_code == 404
        r = client.get(f"/api/v1/scripts/{sid}/download", headers=ro)
        assert r.status_code == 200 and b"Write-Host" in r.content
        assert client.get(f"/api/v1/scripts/{uuid.uuid4()}/download", headers=ro).status_code == 404
        assert client.put(f"/api/v1/scripts/{sid}", headers=op, json={"description": "d", "version": "1.1"}).status_code == 200
        assert client.put(f"/api/v1/scripts/{uuid.uuid4()}", headers=op, json={"description": "d"}).status_code == 404
        other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
        assert client.get(f"/api/v1/scripts/{sid}", headers=other).status_code in (403, 404)
        assert client.delete(f"/api/v1/scripts/{sid}", headers=ca).status_code in (200, 204)
        assert client.delete(f"/api/v1/scripts/{uuid.uuid4()}", headers=ca).status_code == 404


def test_system_types(client):
    code = "t" + uuid.uuid4().hex[:6]
    r = client.post("/api/v1/system-types/", headers=PA, json={"code": code, "label": "T", "category": "os"})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    assert client.post("/api/v1/system-types/", headers=PA, json={"code": code, "label": "T"}).status_code in (400, 409)
    assert client.get("/api/v1/system-types/", headers=testing.token("READ_ONLY", str(uuid.uuid4()))).status_code == 200
    assert client.get("/api/v1/system-types/", headers=PA, params={"include_inactive": True}).status_code == 200
    assert client.put(f"/api/v1/system-types/{tid}", headers=PA, json={"label": "T2", "is_active": False}).json()["label"] == "T2"
    assert client.put(f"/api/v1/system-types/{uuid.uuid4()}", headers=PA, json={"label": "x"}).status_code == 404
    r = client.post(f"/api/v1/system-types/{tid}/versions", headers=PA, json={"label": "v1", "sort_order": 1})
    assert r.status_code == 201, r.text
    vid = r.json()["versions"][0]["id"]
    assert client.post(f"/api/v1/system-types/{uuid.uuid4()}/versions", headers=PA, json={"label": "v"}).status_code == 404
    assert client.delete(f"/api/v1/system-types/{tid}/versions/{vid}", headers=PA).status_code == 200
    assert client.delete(f"/api/v1/system-types/{tid}/versions/{vid}", headers=PA).status_code == 404
    assert client.post("/api/v1/system-types/", headers=testing.token("OPERATOR", str(uuid.uuid4())),
                       json={"code": "z", "label": "z"}).status_code == 403
    assert client.delete(f"/api/v1/system-types/{tid}", headers=PA).status_code == 204
    assert client.delete(f"/api/v1/system-types/{tid}", headers=PA).status_code == 404


def test_settings(client, tenant):
    cid, ca, op, ro = tenant
    uid = str(uuid.uuid4())
    h = testing.token("CLIENT_ADMIN", cid, sub=uid)
    prof = {"id": uid, "email": "u@example.com", "full_name": "U", "role": "CLIENT_ADMIN"}
    with testing.fake_http(lambda req: (200, prof)):
        assert client.get("/api/v1/settings/profile", headers=h).json()["email"] == "u@example.com"
        assert client.put("/api/v1/settings/profile", headers=h, json={"full_name": "V"}).status_code == 200
    with testing.fake_http(lambda req: (404, {"detail": "nope"})):
        assert client.get("/api/v1/settings/profile", headers=h).status_code == 404
        assert client.put("/api/v1/settings/profile", headers=h, json={"full_name": "V"}).status_code == 404
    assert client.get("/api/v1/settings/organization", headers=h).status_code == 200
    r = client.put("/api/v1/settings/organization", headers=h, json={"description": "d", "contact_email": "c@example.com",
                                                                     "retention": {"metrics_days": 365}})
    assert r.status_code == 200 and r.json()["description"] == "d"
    assert client.put("/api/v1/settings/organization", headers=ro, json={"description": "x"}).status_code == 403
    assert client.get("/api/v1/settings/organization", headers=PA).status_code == 200
    assert client.get("/api/v1/settings/organization", headers=testing.token("OPERATOR")).status_code == 403
    assert client.get("/api/v1/settings/notifications", headers=h).status_code == 200
    r = client.put("/api/v1/settings/notifications", headers=h, json={"email_frequency": "daily", "webhook_enabled": False})
    assert r.status_code == 200 and r.json()["email_frequency"] == "daily"
    # thresholds
    d = client.get("/api/v1/settings/thresholds/defaults", headers=h, params={"system_type": "windows"})
    assert d.status_code == 200, d.text
    bundle = d.json()
    with testing.fake_http(lambda req: (200, {"results": []})):
        assert client.put("/api/v1/settings/thresholds/defaults", headers=h, json=bundle, params={"system_type": "windows"}).status_code == 200
        assert client.put("/api/v1/settings/thresholds/defaults", headers=PA, json=bundle, params={"system_type": "windows"}).status_code == 200
    assert client.put("/api/v1/settings/thresholds/defaults", headers=ro, json=bundle, params={"system_type": "windows"}).status_code == 403
    aid = client.post("/api/v1/assets/", headers=op, json={"hostname": "th-01", "system_type": "windows"}).json()["id"]
    assert client.get(f"/api/v1/settings/thresholds/assets/{aid}", headers=h, params=ST).status_code == 200
    assert client.get(f"/api/v1/settings/thresholds/assets/{uuid.uuid4()}", headers=h, params=ST).status_code == 404
    over = {"system_type": "windows", "categories": [{"category": "cpu", "metrics": [
        {"metric_name": "cpu_usage", "warning_threshold": 70, "critical_threshold": 90}]}]}
    with testing.fake_http(lambda req: (200, {"results": [{"status": "ok"}]})):
        r = client.put(f"/api/v1/settings/thresholds/assets/{aid}", headers=h, json=over, params=ST)
        assert r.status_code == 200, r.text
        assert client.delete(f"/api/v1/settings/thresholds/assets/{aid}", headers=h, params=ST).status_code == 204
    with testing.fake_http(lambda req: (200, {"results": [{"status": "failed", "error": "boom"}]})):
        assert client.put(f"/api/v1/settings/thresholds/assets/{aid}", headers=h, json=over, params=ST).status_code >= 400
    assert client.put(f"/api/v1/settings/thresholds/assets/{uuid.uuid4()}", headers=h, json=over, params=ST).status_code == 404
    assert client.delete(f"/api/v1/settings/thresholds/assets/{uuid.uuid4()}", headers=h, params=ST).status_code == 404


def test_health_and_metrics(client):
    assert client.get("/health").status_code == 200
    assert client.get("/metrics").status_code == 200


def _zip(members):
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members:
            zf.writestr(name, data)
    return buf.getvalue()


# Shaped like a package zipped in macOS Finder: folder entries, .DS_Store
# and __MACOSX resource forks next to the scripts.
MAC_ZIP = [
    ("aix-script/", b""),
    ("__MACOSX/._aix-script", b"\x00\x05\x16\x07"),
    ("aix-script/.DS_Store", b"\x00\x00\x00\x01Bud1"),
    ("aix-script/pyproject.toml", b"[project]\nname='aix'\n"),
    ("aix-script/aix_otel/cli.py", b"print('hi')\n"),
    ("aix-script/scripts/aix_collect.ksh", b"#!/bin/ksh\nvmstat 1 1\n"),
]


def test_script_zip_upload_all_clients(client, tenant):
    """Upload New Script sends a .zip; the audit allowlist left zip out (422)."""
    cid, ca, op, ro = tenant
    fake = testing.FakeMinio()
    good = _zip(MAC_ZIP)
    with mock.patch("app.routers.scripts.get_minio_client", return_value=fake):
        # every content type browsers use for zip files
        for i, ct in enumerate(("application/zip", "application/x-zip-compressed", "application/octet-stream")):
            r = client.post("/api/v1/scripts/", headers=op,
                            params={"name": f"aix-{i}", "system_type": "AIX", "client_id": cid},
                            files={"file": ("aix-script.zip", io.BytesIO(good), ct)})
            assert r.status_code == 201, r.text
            assert r.json()["minio_path"].endswith(".zip")
        # All Clients: platform admin sends client_id=all (or nothing), stored with no client
        r = client.post("/api/v1/scripts/", headers=PA,
                        params={"name": "aix-shared", "system_type": "AIX", "client_id": "all"},
                        files={"file": ("aix-script.ZIP", io.BytesIO(good), "application/zip")})
        assert r.status_code == 201, r.text
        shared = r.json()
        assert shared["client_id"] is None
        # a client user sees, reads and downloads the shared script
        names = {s["name"] for s in client.get("/api/v1/scripts/", headers=ro, params={"page_size": 100}).json()["items"]}
        assert "aix-shared" in names and "aix-0" in names
        assert client.get(f"/api/v1/scripts/{shared['id']}", headers=ro).status_code == 200
        r = client.get(f"/api/v1/scripts/{shared['id']}/download", headers=ro)
        assert r.status_code == 200 and r.content == good
        # but cannot change or deprecate it
        assert client.put(f"/api/v1/scripts/{shared['id']}", headers=op, json={"description": "x"}).status_code == 403
        assert client.delete(f"/api/v1/scripts/{shared['id']}", headers=ca).status_code == 403
        # a client user cannot upload for All Clients: "all" stays scoped to their own client
        r = client.post("/api/v1/scripts/", headers=op, params={"name": "own", "client_id": "all"},
                        files={"file": ("a.zip", io.BytesIO(good), "application/zip")})
        assert r.status_code == 201 and r.json()["client_id"] == cid

        def bad(filename, data):
            return client.post("/api/v1/scripts/", headers=op, params={"name": "bad-" + uuid.uuid4().hex[:6], "client_id": cid},
                               files={"file": (filename, io.BytesIO(data), "application/zip")})

        assert bad("fake.zip", b"not a zip").status_code == 422
        assert bad("trunc.zip", good[:200]).status_code == 422
        assert bad("trav.zip", _zip([("../evil.sh", b"x")])).status_code == 422
        assert bad("abs.zip", _zip([("/etc/evil.sh", b"x")])).status_code == 422
        assert bad("exe.zip", _zip([("pkg/tool.exe", b"MZ")])).status_code == 422
        big = io.BytesIO(b"PK\x03\x04" + b"0" * (25 * 1024 * 1024))
        r = client.post("/api/v1/scripts/", headers=op, params={"name": "big", "client_id": cid},
                        files={"file": ("big.zip", big, "application/zip")})
        assert r.status_code == 422 and "25 MB" in r.text


def test_script_validator_accepts_obeds_package():
    """The exact package from the failed upload passes the zip checks."""
    import os
    from app.routers.scripts import _validate_zip_package
    path = os.environ.get("BASELINE_SAMPLE_SCRIPT_ZIP")
    if not path or not os.path.exists(path):
        pytest.skip("sample zip not provided")
    _validate_zip_package(open(path, "rb").read())
