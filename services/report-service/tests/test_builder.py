"""Report builder: validation, layouts CRUD, tenant isolation, preview, PDF."""
import uuid

import pytest

from services.shared import testing
from tests.test_reports import _generate_in_app, seed_tenant

BLOCKS = [
    {"type": "text", "title": "Intro", "options": {"body": "Hello <b>board</b>\n\nSecond paragraph"}},
    {"type": "kpi", "options": {"metric": "health_score"}},
    {"type": "kpi", "title": "Crit", "options": {"metric": "critical_alerts"}},
    {"type": "table", "options": {"dataset": "assets", "columns": ["hostname", "score", "bogus"], "limit": 2}},
    {"type": "table", "options": {"dataset": "alerts"}},
    {"type": "chart", "options": {"series": "alerts_by_severity"}},
    {"type": "chart", "options": {"series": "asset_scores"}},
    {"type": "chart", "options": {"series": "category_health"}},
    {"type": "chart", "options": {"series": "alerts_by_status"}},
    {"type": "findings", "options": {"limit": 2}},
    {"type": "recommendations"},
]


def test_validation_unit():
    from app.services import builder as b

    ok = b.validate_blocks(BLOCKS)
    assert ok[3]["options"] == {"dataset": "assets", "columns": ["hostname", "score"], "limit": 2}
    assert ok[4]["options"]["limit"] == 50 and ok[9]["options"]["limit"] == 2
    assert all(x["id"] for x in ok)
    for bad in ("x", [1], [{"type": "nope"}], [{"type": "kpi", "options": {"metric": "x"}}],
                [{"type": "kpi", "options": []}], [{"type": "table", "options": {"dataset": "x"}}],
                [{"type": "table", "options": {"dataset": "assets", "columns": ["zzz"]}}],
                [{"type": "chart", "options": {}}], [{"type": "text", "options": {"body": "  "}}],
                [{"type": "recommendations"}] * 41):
        with pytest.raises(b.BlockError):
            b.validate_blocks(bad)
    assert b._limit("x", 5, 9) == 5 and b._limit(999, 5, 9) == 9
    cat = b.catalog()
    assert set(cat["types"]) >= {"kpi", "table", "chart", "text"} and cat["datasets"][0]["columns"]


@pytest.fixture(scope="module")
def t(client):
    cid = seed_tenant()
    return cid, testing.token("CLIENT_ADMIN", cid), testing.token("OPERATOR", cid), testing.token("READ_ONLY", cid)


def test_layout_crud_preview_and_pdf(client, t, celery_sent):
    cid, ca, op, ro = t
    base = "/api/v1/reports/builder"
    assert client.get(f"{base}/catalog", headers=ro).status_code == 200
    assert client.post(f"{base}/layouts", headers=ro, json={"client_id": cid, "name": "x", "blocks": []}).status_code == 403
    assert client.post(f"{base}/layouts", headers=op, json={"client_id": str(uuid.uuid4()), "name": "x", "blocks": []}).status_code == 403
    assert client.post(f"{base}/layouts", headers=op, json={"client_id": cid, "name": "x", "blocks": [{"type": "?"}]}).status_code == 422
    r = client.post(f"{base}/layouts", headers=op, json={"client_id": cid, "name": "Board pack", "description": "Monthly", "blocks": BLOCKS})
    assert r.status_code == 201, r.text
    lid = r.json()["id"]
    assert len(r.json()["blocks"]) == len(BLOCKS)
    assert client.get(f"{base}/layouts", headers=ro).json()["items"][0]["id"] == lid
    assert client.get(f"{base}/layouts", headers=ro, params={"client_id": cid}).json()["items"]
    assert client.get(f"{base}/layouts", headers=PA_, params={}).status_code == 200
    assert client.get(f"{base}/layouts/{lid}", headers=ro).json()["name"] == "Board pack"
    r = client.put(f"{base}/layouts/{lid}", headers=op, json={"name": "Board pack v2", "description": "d", "blocks": BLOCKS[:4] + BLOCKS[5:]})
    assert r.status_code == 200 and r.json()["name"] == "Board pack v2"
    assert client.put(f"{base}/layouts/{lid}", headers=op, json={"blocks": "x"}).status_code == 422

    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get(f"{base}/layouts/{lid}", headers=other).status_code in (403, 404)
    assert client.get(f"{base}/layouts", headers=other).json()["items"] == []
    assert client.get(f"{base}/layouts", headers=other, params={"client_id": cid}).status_code == 403
    assert client.post(f"{base}/preview", headers=other, json={"client_id": cid, "blocks": BLOCKS}).status_code == 403

    p = client.post(f"{base}/preview", headers=ro, json={"client_id": cid, "blocks": BLOCKS,
                                                          "date_range": {"start": "2020-01-01", "end": "2099-01-01"}})
    assert p.status_code == 200, p.text
    blocks = p.json()["blocks"]
    assert blocks[1]["label"] == "Overall health" and isinstance(blocks[1]["value"], (int, float))
    assert blocks[3]["columns"] == ["hostname", "score"] and len(blocks[3]["rows"]) == 2
    sev = {x["label"]: x["value"] for x in blocks[5]["points"]}
    assert sev["Critical"] >= 1 and max(x["pct"] for x in blocks[5]["points"]) == 100
    assert blocks[9]["entries"] and len(blocks[9]["entries"]) <= 2

    r = client.post(f"{base}/layouts/{lid}/generate", headers=op, json={"date_range": {"start": "2020-01-01", "end": "2099-01-01"}})
    assert r.status_code == 202 and celery_sent.called
    rid = r.json()["report_id"]
    assert _generate_in_app(client, rid) is True
    d = client.get(f"/api/v1/reports/{rid}/download", headers=ro)
    assert d.status_code == 200 and d.content[:4] == b"%PDF"
    assert client.post(f"{base}/layouts/{lid}/generate", headers=ro, json={}).status_code == 403

    assert client.delete(f"{base}/layouts/{lid}", headers=op).status_code == 403
    assert client.delete(f"{base}/layouts/{lid}", headers=ca).status_code == 204
    assert client.get(f"{base}/layouts/{lid}", headers=ca).status_code == 404


def test_builder_html_escapes_user_text():
    from types import SimpleNamespace

    from app.services.report_generator import render_html

    rep = SimpleNamespace(parameters={"title": "<script>x</script>", "blocks": [
        {"type": "text", "options": {"body": "<img src=x onerror=alert(1)>"}}]}, client_id="c", generated_at=None)
    html = render_html(None, {"client_name": "C"}, rep)
    assert "<script>x" not in html and "<img src=x" not in html and "&lt;img" in html


PA_ = testing.token("PLATFORM_ADMIN")
