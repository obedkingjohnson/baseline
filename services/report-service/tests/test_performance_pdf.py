"""Asset Performance tab PDF (client UAT-089): selected categories, current
evaluation and recommendations, downloadable by every role including Read-Only."""
import json
import uuid

import pytest

from services.shared import testing


def _seed():
    cid, aid, bare = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    testing.owner_sql("INSERT INTO clients (id,name,is_active,created_at,updated_at) VALUES ($1,'Perf Ltd',true,now(),now())", cid)
    for a, host in ((aid, "aix prod 01"), (bare, "no-analysis")):
        testing.owner_sql("INSERT INTO assets (id,tenant_id,hostname,status,system_type,os_version,created_at,updated_at)"
                          " VALUES ($1,$2,$3,'ONLINE','LINUX','AIX 7.3',now(),now())", a, cid, host)
    uploads = []
    for i, (date, score, cpu_sev) in enumerate((("2026-10-01T00:00:00Z", 90, "healthy"), ("2026-10-10T00:00:00Z", 88, "warning"))):
        up = uuid.uuid4(); uploads.append(str(up))
        testing.owner_sql("INSERT INTO upload_records (id,filename,original_name,file_size,checksum,content_type,client_id,"
                          "asset_id,status,minio_path,metadata_json,created_at,updated_at) VALUES ($1,'f','f',1,$2,'x',$3,$4,'completed','u/f','{}',now(),now())",
                          up, uuid.uuid4().hex, str(cid), str(aid))
        parsed = {"date": date, "overall_score_evaluation": {"warning_below": 70, "critical_below": 40}, "categories": {
            "cpu_processor": {"status": cpu_sev, "metrics": {
                "utilization_percent": {"value": 85.5 if cpu_sev == "warning" else 20, "unit": "%", "severity": cpu_sev,
                                        "score": 60, "threshold_warning": 80, "threshold_critical": 90}}},
            "memory": {"status": "healthy", "metrics": {"memory_used_percent": {"value": 40, "unit": "%", "severity": "healthy"}}},
            "network": {"status": "not_assessed", "metrics": {}}}}
        testing.owner_sql("INSERT INTO output_file_analyses (id,upload_id,asset_id,tenant_id,status,overall_health_score,overall_status,"
                          "parsed_metrics,health_checks,completed_at,created_at,os_type,parser_used,raw_sections,error_message)"
                          " VALUES ($1,$2,$3,$4,'completed',$5,'healthy',$6::jsonb,'[]'::jsonb,now(),now(),'aix','json','{}'::jsonb,'')",
                          uuid.uuid4(), up, aid, cid, score, json.dumps(parsed))
    return str(cid), str(aid), str(bare), uploads


@pytest.fixture(scope="module")
def perf(client):
    return _seed()


def _url(aid):
    return f"/api/v1/reports/performance/{aid}/pdf"


@pytest.mark.parametrize("role", ["READ_ONLY", "AUDITOR", "OPERATOR", "CLIENT_ADMIN"])
def test_every_tenant_role_can_export(client, perf, role):
    cid, aid, _, _ = perf
    r = client.get(_url(aid), headers=testing.token(role, cid), params={"categories": "cpu_processor,memory"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF"
    disp = r.headers["content-disposition"]
    assert disp.startswith('attachment; filename="Baseline-Pro_aix-prod-01_performance_') and disp.endswith('.pdf"')


def test_platform_admin_and_specific_upload(client, perf):
    _, aid, _, uploads = perf
    r = client.get(_url(aid), headers=testing.token("PLATFORM_ADMIN"), params={"categories": "memory", "upload_id": uploads[0]})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_rejections(client, perf):
    cid, aid, bare, _ = perf
    ro = testing.token("READ_ONLY", cid)
    assert client.get(_url(aid), headers=ro, params={"categories": "nope"}).status_code == 400
    assert client.get(_url(aid), headers=ro, params={"categories": " , "}).status_code == 400
    assert client.get(_url(aid), headers=ro).status_code == 422
    assert client.get(_url(bare), headers=ro, params={"categories": "memory"}).status_code == 404
    assert client.get(_url(uuid.uuid4()), headers=ro, params={"categories": "memory"}).status_code == 404
    assert client.get(_url(aid), headers=ro, params={"categories": "memory", "upload_id": str(uuid.uuid4())}).status_code == 404
    other = testing.token("READ_ONLY", str(uuid.uuid4()))
    assert client.get(_url(aid), headers=other, params={"categories": "memory"}).status_code == 404
    assert client.get(_url(aid), params={"categories": "memory"}).status_code in (401, 403)


def test_content_follows_selection_and_latest_file(perf):
    """Render the HTML the PDF is made from: only selected categories, the
    latest generated file, the capped headline and the recommendation text."""
    import asyncio

    from app.services.report_generator import gather_performance, render_performance_html
    from services.shared.utils.database import create_engine, get_session_factory

    cid, aid, _, _ = perf

    async def run():
        import os
        engine = create_engine(os.environ["MIGRATION_DATABASE_URL"])
        try:
            async with get_session_factory(engine)() as s:
                asset = {"id": aid, "hostname": "aix prod 01", "os_version": "AIX 7.3", "client_name": "Perf Ltd"}
                return await gather_performance(asset, ["cpu_processor", "network"], None, s)
        finally:
            await engine.dispose()

    data = asyncio.run(run())
    assert [c["key"] for c in data["categories"]] == ["cpu_processor", "network"]
    assert data["headline"] == {"score": 88, "severity": "healthy"}
    assert data["gates"] == {"warning_below": 70, "critical_below": 40}
    assert len(data["history"]) == 2 and data["history"][-1]["score"] == 88
    assert data["history"][-1]["severity"] == "healthy"
    html = render_performance_html(data, "Ada")
    assert "Performance Report" in html and "Output file generated" in html and "Perf Ltd" in html
    assert "utilization percent is 85.5 % (Moderate)." in html
    assert "Machine ID" in html
    assert "Categories exported" not in html
    assert "Identify the busiest processes" in html
    assert "No data collected for this category." in html  # network selected but empty
    assert "Memory Used Percent" not in html  # memory not selected
    assert "Period</strong>" not in html


def test_headline_rules():
    from app.services.report_generator import _headline
    assert _headline(95, "healthy", ["critical"]) == {"score": 95, "severity": "healthy"}
    assert _headline(69, "warning", ["warning"], gates={"low_below": 85, "warning_below": 50, "critical_below": 40}) == {"score": 69, "severity": "low"}
    assert _headline(None, None, []) == {"score": None, "severity": "not_assessed"}
    assert _headline(80, "healthy", ["informational"]) == {"score": 80, "severity": "healthy"}
    rulebook = _headline(50, "critical", ["critical"], preserve_score=True)
    assert rulebook["score"] == 50
    assert rulebook["score"] == _headline(50, "critical", [], preserve_score=True)["score"]
