"""Reports: generation, PDF, export (CSV/XLSX/JSON), schedules and e-mail delivery."""
import io
import json
import uuid
from unittest import mock

import pytest

from services.shared import testing

PA = testing.token("PLATFORM_ADMIN")


def seed_tenant():
    cid = uuid.uuid4()
    testing.owner_sql("INSERT INTO clients (id,name,is_active,created_at,updated_at) VALUES ($1,'Acme Ltd',true,now(),now())", cid)
    for i, (status, score) in enumerate((("CRITICAL", 35.0), ("ONLINE", 92.0), ("UNKNOWN", None))):
        aid = uuid.uuid4()
        testing.owner_sql("INSERT INTO assets (id,tenant_id,hostname,status,system_type,cpu_cores,memory_gb,created_at,updated_at)"
                          " VALUES ($1,$2,$3,$4,'LINUX',4,16,now(),now())", aid, cid, f"=cmd-{i}" if i == 0 else f"host-{i}", status)
        if score is None:
            continue
        up = uuid.uuid4()
        testing.owner_sql("INSERT INTO upload_records (id,filename,original_name,file_size,checksum,content_type,client_id,"
                          "asset_id,status,minio_path,metadata_json,created_at,updated_at) VALUES ($1,'f','f',1,$2,'x',$3,$4,'completed','u/f','{}',now(),now())",
                          up, uuid.uuid4().hex, str(cid), str(aid))
        sev = "critical" if score < 50 else "healthy"
        parsed = {"date": "2026-10-01T00:00:00Z", "os_type": "linux", "categories": {
            "memory": {"status": sev, "metrics": {"total_memory_mb": {"value": 16384, "unit": "MB"}}},
            "configuration_tuning_compliance": {"status": "warning", "findings": [1]}}}
        checks = [{"severity": "critical", "message": "Disk full", "category": "filesystem"},
                  {"severity": "warning", "message": "Weak config", "category": "configuration_tuning_compliance"},
                  {"severity": "warning", "message": "Licence", "category": "licensing_security"}]
        testing.owner_sql("INSERT INTO output_file_analyses (id,upload_id,asset_id,tenant_id,status,overall_health_score,overall_status,"
                          "parsed_metrics,health_checks,completed_at,created_at,os_type,parser_used,raw_sections,error_message)"
                          " VALUES ($1,$2,$3,$4,'completed',$5,$6,$7::jsonb,$8::jsonb,now(),now(),'linux','json','{}'::jsonb,'')",
                          uuid.uuid4(), up, aid, cid, int(score), sev, json.dumps(parsed), json.dumps(checks))
        testing.owner_sql("INSERT INTO alerts (id,asset_id,client_id,severity,title,status,escalation_count,created_at,updated_at)"
                          " VALUES ($1,$2,$3,'critical','Disk full','OPEN',0,now(),now())", uuid.uuid4(), aid, cid)
    return str(cid)


@pytest.fixture(scope="module")
def tenant(client):
    cid = seed_tenant()
    return cid, testing.token("CLIENT_ADMIN", cid), testing.token("OPERATOR", cid), testing.token("READ_ONLY", cid)


@pytest.fixture(scope="module")
def templates(client, tenant):
    r = client.get("/api/v1/reports/templates", headers=tenant[3])
    assert r.status_code == 200 and len(r.json()) >= 4
    return {t["name"]: t["id"] for t in r.json()}


def _generate_in_app(client, report_id):
    """Run the Celery task body exactly as the worker does (own loop, own engine)."""
    from app.tasks.report_tasks import generate_report_task
    return generate_report_task.run(report_id)


def test_generate_every_template_and_download(client, tenant, templates, celery_sent):
    cid, ca, op, ro = tenant
    for name, tid in templates.items():
        r = client.post("/api/v1/reports/generate", headers=op, json={
            "client_id": cid, "template_id": tid, "parameters": {"date_range": {"start": "2020-01-01", "end": "2099-01-01"}}})
        assert r.status_code == 202, r.text
        rid = r.json()["report_id"]
        assert celery_sent.called
        assert client.get(f"/api/v1/reports/{rid}/download", headers=ro).status_code == 400  # not ready
        assert _generate_in_app(client, rid) is True, name
        d = client.get(f"/api/v1/reports/{rid}/download", headers=ro)
        assert d.status_code == 200 and d.content[:4] == b"%PDF"
    assert client.post("/api/v1/reports/generate", headers=ro, json={"client_id": cid, "template_id": tid}).status_code == 403
    assert client.post("/api/v1/reports/generate", headers=op, json={"client_id": str(uuid.uuid4()), "template_id": tid}).status_code == 403
    assert client.post("/api/v1/reports/generate", headers=op, json={"client_id": cid, "template_id": str(uuid.uuid4())}).status_code == 404
    lst = client.get("/api/v1/reports/", headers=ro).json()
    assert lst["total"] >= len(templates)
    for params in ({"status": "completed"}, {"client_id": cid}, {"template_id": tid}, {"page_size": 1}):
        assert client.get("/api/v1/reports/", headers=ro, params=params).status_code == 200
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get("/api/v1/reports/", headers=other).json()["total"] == 0
    assert client.get(f"/api/v1/reports/{rid}/download", headers=other).status_code in (403, 404)
    assert client.get(f"/api/v1/reports/{uuid.uuid4()}/download", headers=ro).status_code == 404
    assert client.delete(f"/api/v1/reports/{rid}", headers=op).status_code == 403
    assert client.delete(f"/api/v1/reports/{rid}", headers=ca).status_code == 204
    assert client.delete(f"/api/v1/reports/{rid}", headers=ca).status_code == 404


def test_export_formats(client, tenant, templates):
    cid, ca, op, ro = tenant
    rid = client.post("/api/v1/reports/generate", headers=op, json={"client_id": cid, "template_id": templates["executive"]}).json()["report_id"]
    r = client.get(f"/api/v1/reports/{rid}/export", headers=ro, params={"format": "json"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    body = r.json()
    assert body["summary"]["total_assets"] == 3 and len(body["assets"]) == 3 and body["alerts"]
    for section in ("assets", "alerts", "findings", "categories"):
        r = client.get(f"/api/v1/reports/{rid}/export", headers=ro, params={"format": "csv", "section": section})
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    csv_text = client.get(f"/api/v1/reports/{rid}/export", headers=ro, params={"format": "csv"}).content.decode("utf-8-sig")
    assert "'=cmd-0" in csv_text  # formula injection neutralised
    r = client.get(f"/api/v1/reports/{rid}/export", headers=ro, params={"format": "xlsx"})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(r.content))
    assert {"Summary", "Assets", "Alerts", "Findings", "Categories"} <= set(wb.sheetnames)
    assert client.get(f"/api/v1/reports/{rid}/export", headers=ro, params={"format": "pdf"}).status_code == 422
    assert client.get(f"/api/v1/reports/{uuid.uuid4()}/export", headers=ro).status_code == 404
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get(f"/api/v1/reports/{rid}/export", headers=other).status_code in (403, 404)


def test_exporter_unit():
    from app.services.exporter import build_export
    with pytest.raises(ValueError):
        build_export({}, "pdf")
    with pytest.raises(ValueError):
        build_export({}, "csv", "nope")
    content, mt, ext = build_export({"assets": [{"hostname": "@x", "generated_at": None}]}, "csv")
    assert ext == "csv" and b"'@x" in content


def test_schedules_and_email_delivery(client, tenant, templates, celery_sent, monkeypatch):
    cid, ca, op, ro = tenant
    body = {"client_id": cid, "template_id": templates["executive"], "name": "Weekly", "frequency": "weekly",
            "recipients": ["ops@example.com"], "next_run_at": "2020-01-01T00:00:00Z"}
    assert client.post("/api/v1/reports/schedules", headers=op, json={**body, "recipients": ["not-an-email"]}).status_code == 422
    assert client.post("/api/v1/reports/schedules", headers=ro, json=body).status_code == 403
    assert client.post("/api/v1/reports/schedules", headers=op, json={**body, "client_id": str(uuid.uuid4())}).status_code == 403
    r = client.post("/api/v1/reports/schedules", headers=op, json=body)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert client.get("/api/v1/reports/schedules", headers=ro).json()
    assert client.get("/api/v1/reports/schedules", headers=PA, params={"client_id": cid}).status_code == 200
    r = client.put(f"/api/v1/reports/schedules/{sid}", headers=op, json={"recipients": ["a@example.com", "b@example.com"], "frequency": "daily"})
    assert r.status_code == 200 and r.json()["recipients"] == ["a@example.com", "b@example.com"]
    assert client.put(f"/api/v1/reports/schedules/{sid}", headers=op, json={"recipients": ["bad"]}).status_code == 422
    assert client.put(f"/api/v1/reports/schedules/{uuid.uuid4()}", headers=op, json={"name": "x"}).status_code == 404

    # Trigger, generate: SMTP not configured -> recorded, nothing sent.
    rid = client.post(f"/api/v1/reports/schedules/{sid}/trigger", headers=op).json()["report_id"]
    assert _generate_in_app(client, rid)
    rep = [x for x in client.get("/api/v1/reports/", headers=ro).json()["items"] if x["id"] == rid][0]
    assert rep["delivery_status"] == "not_configured" and rep["schedule_id"] == sid

    # SMTP configured: the PDF is attached and sent to every recipient.
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "reports@example.com")
    monkeypatch.setenv("SMTP_USERNAME", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "generated-test-value")
    with mock.patch("smtplib.SMTP") as smtp:
        rid2 = client.post(f"/api/v1/reports/schedules/{sid}/trigger", headers=op).json()["report_id"]
        assert _generate_in_app(client, rid2)
        server = smtp.return_value
        msg = server.send_message.call_args[0][0]
        assert "a@example.com" in msg["To"] and "b@example.com" in msg["To"]
        assert any(p.get_content_type() == "application/pdf" for p in msg.iter_attachments())
        server.starttls.assert_called_once()
        r = client.post(f"/api/v1/reports/{rid2}/resend", headers=op)
        assert r.status_code == 200 and r.json()["delivery_status"] == "sent"
    with mock.patch("smtplib.SMTP", side_effect=OSError("refused")):
        assert client.post(f"/api/v1/reports/{rid2}/resend", headers=op).json()["delivery_status"] == "failed"
    adhoc = client.post("/api/v1/reports/generate", headers=op, json={"client_id": cid, "template_id": templates["executive"]}).json()["report_id"]
    assert client.post(f"/api/v1/reports/{adhoc}/resend", headers=op).status_code == 400
    assert client.post(f"/api/v1/reports/{uuid.uuid4()}/resend", headers=op).status_code == 404

    # Beat task path: due schedules become reports.
    from app.services.scheduler import _calculate_next_run
    from app.models.report import ScheduleFrequency
    from datetime import datetime, timezone
    base = datetime(2026, 1, 31, tzinfo=timezone.utc)
    assert _calculate_next_run(ScheduleFrequency.monthly, base).month == 2
    assert _calculate_next_run(ScheduleFrequency.once, base) == base
    assert _calculate_next_run(ScheduleFrequency.daily, base).tzinfo is not None
    assert client.post(f"/api/v1/reports/schedules/{uuid.uuid4()}/trigger", headers=op).status_code == 404
    from app.tasks.report_tasks import check_scheduled_reports_task
    created = check_scheduled_reports_task()
    assert len(created) >= 1 and celery_sent.called
    assert client.delete(f"/api/v1/reports/schedules/{sid}", headers=op).status_code == 403
    assert client.delete(f"/api/v1/reports/schedules/{sid}", headers=ca).status_code == 204
    assert client.delete(f"/api/v1/reports/schedules/{sid}", headers=ca).status_code == 404


def test_mailer_unit(monkeypatch):
    from services.shared import mailer
    monkeypatch.delenv("SMTP_HOST", raising=False)
    with pytest.raises(mailer.MailError):
        mailer.send_mail(["a@example.com"], "s", "b")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "r@example.com")
    with pytest.raises(mailer.MailError):
        mailer.send_mail(["bad"], "s", "b")
    with pytest.raises(mailer.MailError):
        mailer.send_mail(["a@example.com"], "s\r\nBcc: x@example.com", "b")
    monkeypatch.setenv("SMTP_SSL", "true")
    with mock.patch("smtplib.SMTP_SSL") as ssl_smtp:
        mailer.send_mail(["a@example.com"], "s", "b")
        assert ssl_smtp.called


def test_health(client):
    assert client.get("/health").status_code == 200


def test_pdf_rendering_is_escaped_and_offline():
    from app.services import report_generator as rg
    html = rg._jinja_env.from_string("{{ x }}").render(x='<img src="http://169.254.169.254/">')
    assert "<img" not in html
    with pytest.raises(ValueError):
        rg._no_remote_fetch("http://169.254.169.254/")
    assert rg.html_to_pdf('<p>ok</p><img src="http://example.invalid/x.png">')[:4] == b"%PDF"
