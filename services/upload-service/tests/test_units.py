"""Unit tests for upload-service helpers (parsers, MinIO wrapper, bridges)."""
import asyncio
import io
import json
import tarfile
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services.shared import testing


def run(c):
    return asyncio.run(c)


def test_validate_and_metadata():
    from app.services import upload_service as us
    ok = us.validate_file_type("application/json", "a.json")
    assert ok.is_valid
    bad = us.validate_file_type("application/x-msdownload", "a.exe")
    assert not bad.is_valid and len(bad.errors) == 2
    mismatch = us.validate_file_type("text/csv", "a.json")
    assert not mismatch.is_valid
    assert len(us.calculate_checksum(b"abc")) == 32
    m = us.extract_metadata("CLIENT1_SYS2_20260101T120000Z.json")
    assert isinstance(m, dict)
    assert us.extract_metadata("random.bin")["pattern_matched"] in (False, True)
    assert us._parse_timestamp("not a time") is None
    assert us._parse_timestamp("20260101T120000Z") is not None
    assert us._parse_timestamp("2026-01-01T12:00:00") is not None


def test_content_parsers():
    from app.services import upload_service as us
    rec = SimpleNamespace(metadata_json=None)
    assert us._parse_json_content(json.dumps([{"cpu": 1, "mem": 2, "timestamp": 1}, 3]).encode(), rec) == (2, 2)
    with pytest.raises(Exception):
        us._parse_json_content(b"{bad", rec)
    assert us._parse_xml_content(b"<a><cpu>1</cpu><mem>2</mem></a>", rec) == (1, 2)
    with pytest.raises(Exception):
        us._parse_xml_content(b"\xff\xfe", rec)
    assert us._parse_csv_content(b"a,b\n1,2\n3,4\n", rec) == (2, 4)
    assert us._parse_csv_content(b"\n\n", rec) == (0, 0)
    with pytest.raises(Exception):
        us._parse_csv_content(b"\xff", rec)
    assert us._parse_text_content(b"cpu = 5\nmem: 3\nhello\n", rec) == (3, 2)
    with pytest.raises(Exception):
        us._parse_text_content(b"\xff", rec)


def test_process_upload_all_types(client):
    """process_upload downloads from storage and parses by content type."""
    from app.models.upload import UploadRecord, UploadStatus
    from app.services import upload_service as us
    from services.shared import rls

    store = testing.FakeMinio()
    cases = [("application/json", b'{"cpu": 1}', "COMPLETED"), ("text/xml", b"<a><b>1</b></a>", "COMPLETED"),
             ("text/csv", b"a,b\n1,2", "COMPLETED"), ("text/plain", b"k=v", "COMPLETED"),
             ("application/zip", b"PK", "FAILED"), ("text/plain", None, "FAILED")]

    import os

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def go():
        out = []
        # A private engine: the app's pool must not hold connections from this loop.
        engine = create_async_engine(os.environ["DATABASE_URL"])
        factory = async_sessionmaker(engine, expire_on_commit=False)
        with rls.system_context():
            async with factory() as s:
                for ct, body, _ in cases:
                    uid = uuid.uuid4()
                    path = None
                    if body is not None:
                        store.put_object("uploads", f"{uid}.bin", io.BytesIO(body), len(body))
                        path = f"uploads/{uid}.bin"
                    s.add(UploadRecord(id=uid, filename="f", original_name="f", file_size=1,
                                       checksum=uuid.uuid4().hex, content_type=ct, client_id=str(uuid.uuid4()),
                                       status=UploadStatus.PENDING, minio_path=path, metadata_json={}))
                    await s.commit()
                    out.append((await us.process_upload(s, uid)).status)
                with pytest.raises(Exception):
                    await us.process_upload(s, uuid.uuid4())
        await engine.dispose()
        return out
    statuses = run(go())
    assert [str(getattr(x, "value", x)).upper() for x in statuses] == [c[2] for c in cases]


def test_json_analysis_helpers():
    from app.services import json_analysis as ja
    mid, ts = ja.parse_filename("host-1-20260101T000000Z.tar.gz")
    assert mid == "host-1" and ts.year == 2026
    bare, bare_ts = ja.parse_filename("00AABBCCDDEE-20261120T120000Z")
    assert bare == "00AABBCCDDEE" and bare_ts.year == 2026
    with pytest.raises(ja.FilenameFormatError):
        ja.parse_filename("nope.tar.gz")
    hinted_id, hinted_ts = ja.filename_hint("aix-snapit.aix-lab-01_22-04-2025 copy")
    assert hinted_id == "" and hinted_ts is None
    payload = ja.load_diagnostic_payload(b'{"schema_version":"2.0","machine":{"hostname":"lab","id":"lab-1"},"categories":{"cpu":{"metrics":{"wait_percent":{"value":7,"unit":"%"}}}},"findings":[{"severity":"warning","message":"busy","category":"cpu"}]}')
    assert payload["machine"]["hostname"] == "lab"
    parsed = ja.parse_diagnostic_json(payload, "", datetime(2026, 8, 23, tzinfo=timezone.utc))
    assert parsed["parsed_metrics"]["hostname"] == "lab"
    assert parsed["overall_health_score"] <= 69
    with pytest.raises(ja.TarGzExtractionError):
        ja.load_diagnostic_payload(b"this is not json or an archive")
    with pytest.raises(ja.TarGzExtractionError):
        ja.extract_json_from_targz(b"not a tarball")
    empty = io.BytesIO()
    with tarfile.open(fileobj=empty, mode="w:gz") as t:
        b = b"hello"; ti = tarfile.TarInfo("x.txt"); ti.size = len(b); t.addfile(ti, io.BytesIO(b))
    with pytest.raises(ja.TarGzExtractionError):
        ja.extract_json_from_targz(empty.getvalue())
    bad = io.BytesIO()
    with tarfile.open(fileobj=bad, mode="w:gz") as t:
        b = b"{not json"; ti = tarfile.TarInfo("r.json"); ti.size = len(b); t.addfile(ti, io.BytesIO(b))
    with pytest.raises(ja.TarGzExtractionError):
        ja.extract_json_from_targz(bad.getvalue())
    assert ja._derive_overall_status({"overall_status": "warning"}) in ("warning", "WARNING")
    assert ja._derive_overall_status({}, [{"severity": "critical"}]).lower() == "critical"
    assert ja._derive_overall_status({}, []).lower() in ("healthy", "ok", "unknown")
    assert 0 <= ja._compute_health_score([{"severity": "critical"}] * 20) <= 100


def test_minio_wrapper_errors(monkeypatch):
    from app.services.minio_client import MinioClient
    c = MinioClient()
    c.ensure_bucket_exists("b1")
    c.ensure_bucket_exists("b1")
    c.upload_file(b"hello", object_name="o", bucket_name="b1", content_type="text/plain")
    c.upload_file(io.BytesIO(b"x"), bucket_name="b1")
    assert c.download_file("o", bucket_name="b1") == b"hello"
    assert c.get_presigned_url("o", bucket_name="b1").startswith("https://")
    assert "o" in c.list_objects(bucket_name="b1")
    c.delete_file("o", bucket_name="b1")
    with pytest.raises(Exception):
        c.download_file("missing", bucket_name="b1")

    def boom(*a, **k):
        raise RuntimeError("down")
    raw = c.get_client()
    for name in ("bucket_exists", "put_object", "presigned_get_object", "remove_object", "list_objects"):
        monkeypatch.setattr(raw, name, boom, raising=False)
    for call in (lambda: c.ensure_bucket_exists("x"), lambda: c.get_presigned_url("o", bucket_name="b"),
                 lambda: c.delete_file("o", bucket_name="b"), lambda: c.list_objects(bucket_name="b")):
        with pytest.raises(Exception):
            call()
    c.close()


def test_alert_bridge_paths():
    from app.services import alert_bridge as ab
    s = SimpleNamespace(alert_service_url="http://alert", internal_service_token="t")
    with testing.fake_http(lambda r: (200, {"deleted": 3})):
        assert run(ab.delete_alerts_for_upload("u", s)) == 3
        assert run(ab.delete_alerts_for_asset("a", s)) == 3
        run(ab.promote_latest_alerts("a", "u", s))
        run(ab.promote_latest_alerts("a", None, s))
    with testing.fake_http(lambda r: (500, {})):
        assert run(ab.delete_alerts_for_upload("u", s)) == 0
        assert run(ab.delete_alerts_for_asset("a", s)) == 0
        with pytest.raises(RuntimeError):
            run(ab.delete_alerts_for_asset("a", s, strict=True))
        run(ab.promote_latest_alerts("a", "u", s))
    assert ab._finding_payload({"severity": "info"}) is None
    assert ab._finding_payload({"severity": "critical", "message": "m", "type": "disk"})
    # A rulebook Low/Moderate finding alerts only when the grader marked it.
    assert ab._finding_payload({"severity": "informational", "rulebook_alert": False, "message": "note"}) is None
    alerted = ab._finding_payload({"severity": "informational", "rulebook_alert": True, "message": "moderate", "type": "check"})
    assert alerted and alerted.get("severity")


def test_thresholds_metrics_and_raw_grade():
    """Drive the evaluator, the metrics bridge, and a raw rulebook grade.

    These are the paths an analysed upload uses after the file is stored.
    """
    from datetime import datetime, timezone

    from app.services.metrics_bridge import extract_readings, metric_key, push_metric_readings
    from app.services.rulebook_runner import grade_upload
    from app.services.threshold_evaluator import apply_thresholds
    from services.shared.assessment import config_from_payload

    result = apply_thresholds({
        "parsed_metrics": {
            "categories": {
                "cpu": {"metrics": {
                    "utilization_percent": {"value": 95, "unit": "%"},
                    "wait_percent": {"value": 1, "unit": "%", "threshold_warning": 20, "threshold_critical": 40},
                    "logical_cpu_count": {"value": 8},
                    "disabled_metric": {"value": 3},
                    "notes": {"value": {"detail": "busy"}, "severity": "warning", "unit": ""},
                    "flag": {"value": True, "severity": "healthy"},
                    "bare": 12,
                }},
                "skip-me": "not a category",
            },
            "groups": [{"group_name": "cpu", "metrics": [{"metric_name": "utilization_percent"}, {"metric_name": "missing"}]}],
        },
        "findings": [
            "ignore",
            {"category": "cpu", "metric": "utilization_percent", "severity": "critical"},
            {"category": "disk", "metric": "queue_depth", "severity": "warning", "message": "queue is deep"},
            {"category": "network", "metric": "note", "severity": "informational"},
        ],
    }, {
        "metrics": {
            ("cpu_processor", "utilization_percent"): {
                "warning_threshold": 80, "critical_threshold": 90, "direction": "above", "origin": "asset_override",
            },
            ("cpu_processor", "disabled_metric"): {"enabled": False},
            ("cpu_processor", "wait_percent"): {"direction": "sideways"},
        },
        "overall_warning_score": 70,
        "overall_critical_score": 40,
        "source": "collector",
    })
    assert result["overall_status"] in ("warning", "critical")
    assert result["overall_health_score"] <= 69
    cpu = result["parsed_metrics"]["categories"]["cpu_processor"]["metrics"]
    assert cpu["utilization_percent"]["severity"] == "critical"
    assert cpu["logical_cpu_count"]["severity"] == "informational"
    assert cpu["disabled_metric"]["severity"] == "not_assessed"
    assert any(f.get("metric") == "queue_depth" for f in result["findings"])
    messages = " ".join(f.get("message", "") for f in result["parsed_metrics"]["categories"]["cpu_processor"]["findings"])
    assert "was reported" not in messages
    assert "Moderate" in messages

    when = datetime.now(timezone.utc)
    parsed = {"categories": {"cpu_processor": {"metrics": {
        "utilization_percent": {"value": 1.5, "unit": "%"},
        "hostname": "aix",
        "flag": True,
    }}}}
    readings = extract_readings(parsed, when)
    assert len(readings) == 1 and readings[0]["value"] == 1.5
    assert extract_readings(None, when) == []
    assert extract_readings({"categories": ["nope"]}, when) == []
    assert len(metric_key("cpu_processor", "a_very_long_metric_name_that_overflows")) <= 32
    settings = SimpleNamespace(analytics_service_url="http://analytics", internal_service_token="t")
    with testing.fake_http(lambda r: (200, {})):
        assert run(push_metric_readings("asset-1", parsed, when, settings)) == 1
    with testing.fake_http(lambda r: (500, {})):
        assert run(push_metric_readings("asset-1", parsed, when, settings)) == 0
    assert run(push_metric_readings("", parsed, when, settings)) == 0

    def explode(*a, **k):
        raise RuntimeError("analytics down")

    import httpx
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(httpx.AsyncClient, "post", explode)
        assert run(push_metric_readings("asset-1", parsed, when, settings)) == 0

    cfg = config_from_payload({})
    raw = (
        b"##### [C13]\nFilesystem 512-blocks Used Available Capacity Mounted on\n"
        b"/dev/hd4 1048576 20000 1000000 2% /\n"
    )
    graded = grade_upload("00AABBCCDDEE-20261120T120000Z", raw, "raw", cfg, filename_machine_id="00AABBCCDDEE")
    assert graded["input_kind"] == "raw_command_output"
    assert graded["raw_sections"]["collection"].startswith("#####")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        body = b"{}"
        info = tarfile.TarInfo("r.json")
        info.size = len(body)
        archive.addfile(info, io.BytesIO(body))
    assert grade_upload("host-20260101T000000Z.tar.gz", buf.getvalue(), None, cfg) is None
    forced = grade_upload("host-20260101T000000Z.tar.gz", buf.getvalue(), "raw", cfg)
    assert forced["input_kind"] == "raw_command_output"
    snap = grade_upload(
        "aix-snapit.aix-lab-01_22-04-2025 copy",
        b"hostname\naix-lab-01\n",
        None,
        cfg,
        uploaded_at=when,
    )
    assert snap is not None
    assert snap["input_kind"] == "raw_command_output"
    assert "No ##### command markers" in snap["parsed_metrics"]["capture_note"]
    assert snap["parsed_metrics"]["date"]
    real = (
        b"date\n################################\nTue Apr 22 17:16:44 GMT 2025\n\n"
        b"uname -a\n################################\nAIX aix-lab-01 2 7 00AABBCCDDEE\n\n"
        b"oslevel -s\n################################\n7200-05-01-2038\n"
    )
    graded_snap = grade_upload("aix-snapit.aix-lab-01", real, None, cfg, uploaded_at=when)
    assert "capture_note" not in graded_snap["parsed_metrics"]
    assert graded_snap["parsed_metrics"]["machine_id"] == "00AABBCCDDEE"
    assert graded_snap["parsed_metrics"]["os_level"] == "7200-05-01-2038"
    assert graded_snap["overall_health_score"] > 0
