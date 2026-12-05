"""The agent file stays importable and its offline behaviour is local."""

import importlib.util
import io
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("baseline_agent", ROOT / "collectors" / "baseline-agent.py")
agent = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(agent)


def test_https_is_required_and_backoff_is_capped():
    try:
        agent.require_https("http://example.test")
    except SystemExit as exc:
        assert "HTTPS" in str(exc)
    else:
        raise AssertionError("http was accepted")
    assert agent.require_https("https://example.test/") == "https://example.test"
    assert agent.backoff_seconds(1) == 1
    assert agent.backoff_seconds(3) == 4
    assert agent.backoff_seconds(20) == 300


def test_metrics_buffer_round_trip(tmp_path):
    spool = tmp_path / "spool.jsonl"
    agent.append_jsonl(spool, {"heartbeat": True, "points": []})
    agent.append_jsonl(spool, {"heartbeat": True, "points": [{"name": "cpu.used_pct"}]})
    rows = agent.read_jsonl(spool)
    assert len(rows) == 2
    assert rows[1]["points"][0]["name"] == "cpu.used_pct"


def test_script_package_output_is_the_report(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("run.sh", "#!/bin/sh\nprintf '%s\\n' '{\"ok\":true}' > \"$BASELINE_OUTPUT_DIR/out.json\"\n")
    report = agent.run_package(buffer.getvalue(), tmp_path / "work")
    assert json.loads(report) == {"ok": True}


def test_unsafe_package_is_rejected(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("../escape.sh", "echo no\n")
    try:
        agent.safe_extract(buffer.getvalue(), tmp_path / "bad")
    except ValueError as exc:
        assert "unsafe" in str(exc)
    else:
        raise AssertionError("zip slip was extracted")
