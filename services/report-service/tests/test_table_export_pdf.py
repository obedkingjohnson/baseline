"""Page exports as PDF (Health Analytics, Alerts, Audit Logs): the rows the
page exports as CSV, rendered with the branded template for every role."""
import uuid

import pytest

from services.shared import testing

URL = "/api/v1/reports/export/pdf"


def _body(kind="alerts", **extra):
    return {"kind": kind, "columns": ["Severity", "Title", "Asset"],
            "rows": [["warning", "Max Capacity Percent Threshold", "AIX-LAB"], ["critical", "Disk full", None]],
            "summary": [{"label": "Alerts", "value": 2}], "filters": "Active alerts", **extra}


@pytest.fixture(scope="module")
def tenant(client):
    cid = uuid.uuid4()
    testing.owner_sql("INSERT INTO clients (id,name,is_active,created_at,updated_at) VALUES ($1,'Table Export Ltd',true,now(),now())", cid)
    return str(cid)


@pytest.mark.parametrize("role", ["READ_ONLY", "AUDITOR", "OPERATOR", "CLIENT_ADMIN"])
@pytest.mark.parametrize("kind", ["analytics", "alerts", "audit"])
def test_every_tenant_role_can_export(client, tenant, role, kind):
    r = client.post(URL, headers=testing.token(role, tenant), json=_body(kind))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF"
    names = {"analytics": "health-analytics", "alerts": "alerts", "audit": "audit-logs"}
    disp = r.headers["content-disposition"]
    assert disp.startswith(f'attachment; filename="Baseline-Pro_{names[kind]}_') and disp.endswith('.pdf"')


def test_platform_admin_and_empty_rows(client):
    r = client.post(URL, headers=testing.token("PLATFORM_ADMIN"), json=_body("analytics", rows=[], scope="Example Client"))
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_rejections(client, tenant):
    ro = testing.token("READ_ONLY", tenant)
    assert client.post(URL, json=_body()).status_code in (401, 403)
    assert client.post(URL, headers=ro, json=_body("reports")).status_code == 422
    assert client.post(URL, headers=ro, json=_body(columns=[])).status_code == 422
    assert client.post(URL, headers=ro, json=_body(rows=[["only one cell"]])).status_code == 422
    assert client.post(URL, headers=ro, json=_body(rows=[["warning", "x" * 2001, "a"]])).status_code == 422
    assert client.post(URL, headers=ro, json=_body(summary=[{"label": "n", "value": i} for i in range(7)])).status_code == 422


def test_html_content():
    from app.services.report_generator import render_table_html

    html = render_table_html("alerts", ["Severity", "Title"], [["warning", "<b>Disk</b>"], ["not_assessed", 3]],
                             [{"label": "Alerts", "value": 2}], "Table Export Ltd", "Active alerts", "Ada")
    assert "<h1>Alerts</h1>" in html and "Table Export Ltd" in html and "Active alerts" in html and "Ada" in html
    assert '<span class="badge warning">Moderate</span>' in html and '<span class="badge not_assessed">No data</span>' in html
    assert "&lt;b&gt;Disk&lt;/b&gt;" in html and "<b>Disk</b>" not in html  # escaped
    assert "size:A4 landscape" in html and "2 rows" in html
    audit = render_table_html("audit", ["Action"], [["delete"]], [], "-", "", "Ada")
    assert "<h1>Audit Logs</h1>" in audit and "No filters" in audit
    empty = render_table_html("analytics", ["Asset"], [], [], "All clients", "", "Ada")
    assert "There is no data for the current filters." in empty and "Health Analytics" in empty


def test_tenant_header_shows_own_client(client, tenant, monkeypatch):
    """A tenant user cannot relabel the scope; the header names their client."""
    from app.services import report_generator

    seen = {}
    real = report_generator.render_table_html

    def spy(*a, **k):
        seen["scope"] = a[4]
        return real(*a, **k)

    monkeypatch.setattr(report_generator, "render_table_html", spy)
    r = client.post(URL, headers=testing.token("READ_ONLY", tenant), json=_body(scope="Someone Else Ltd"))
    assert r.status_code == 200
    assert seen["scope"] == "Table Export Ltd"
    client.post(URL, headers=testing.token("PLATFORM_ADMIN"), json=_body(scope="Someone Else Ltd"))
    assert seen["scope"] == "Someone Else Ltd"
