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


def test_live_sample_parsers_cover_linux_aix_and_windows():
    linux = agent.parse_linux(
        "cpu  100 0 50 800 50 0 0 0 0 0\n",
        "cpu  180 0 80 860 80 0 0 0 0 0\n",
        "MemTotal: 1000000 kB\nMemAvailable: 250000 kB\nSwapTotal: 100000 kB\nSwapFree: 40000 kB\n",
        " 8 0 sda 10 0 100 0 5 0 50 0 0 0 0\n",
        " 8 0 sda 20 0 300 0 15 0 150 0 0 0 0\n",
        "eth0: 1000 10 2 0 0 0 0 0 2000 20 4 0 0 0 0 0\n",
        "eth0: 5000 10 6 0 0 0 0 0 8000 20 9 0 0 0 0 0\n",
        "1.50 1.20 0.80 1/100 10\n",
        "5000.5 1000\n",
        [{"mount": "/", "total": 1000, "used": 400}, {"mount": "/var", "total": 100, "used": 90}],
        [{"pid": 7, "name": "sshd", "cpu_pct": 3.2, "mem_pct": 0.4, "rss_bytes": 2000}],
        4,
    )
    names = {row["name"]: row for row in linux["metrics"]}
    assert names["cpu.used_pct"]["value"] == 55.0
    assert names["mem.used_pct"]["value"] == 75.0
    assert names["swap.used_pct"]["value"] == 60.0
    assert names["disk.used_pct"]["value"] == 90.0
    assert names["load.1m"]["value"] == 1.5
    assert names["uptime.seconds"]["value"] == 5000.5
    disk = [row for row in linux["metrics"] if row["name"] == "disk.read_bps" and row["series"] == "device=sda"][0]
    assert disk["value"] == 25600.0
    net = [row for row in linux["metrics"] if row["name"] == "net.rx_bps"][0]
    assert net["value"] == 1000.0
    assert linux["processes"][0]["name"] == "sshd"

    aix = agent.parse_aix(
        "System configuration\n\n   us sy id wa\n   10  5 80  5\n   20  5 70  5\n",
        "Total Paging Space   Percent Used\n     2048MB              12%\n",
        "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/hd4 1000000 500000 500000 50% /\n",
        "Disks tm_act Kbps tps\nhdisk0 1.0 100.0 4.0\n",
        "Name Mtu Network Address Ipkts Ierrs Opkts Oerrs Coll\nen0 1500 link x 10 2 20 3 0\n",
        "  9:01AM  up 3 days,  load average: 0.40, 0.30, 0.20\n",
        "PID %CPU %MEM RSS COMMAND\n12 4.5 1.0 2048 sshd\n",
    )
    aix_names = {row["name"]: row["value"] for row in aix["metrics"] if row["series"] == ""}
    assert aix_names["cpu.used_pct"] == 25.0
    assert aix_names["swap.used_pct"] == 12.0
    assert aix_names["disk.used_pct"] == 50.0
    assert aix_names["load.1m"] == 0.4
    assert aix["processes"][0]["pid"] == 12

    windows = agent.parse_windows(
        "Node,LoadPercentage\nHOST,22\n",
        "Node,FreePhysicalMemory,FreeVirtualMemory,TotalVirtualMemorySize,TotalVisibleMemorySize\nHOST,256000,512000,2048000,1024000\n",
        "Node,DeviceID,FreeSpace,Size\nHOST,C:,100,1000\n",
        "Node,DiskReadBytesPersec,DiskWriteBytesPersec,Name\nHOST,10,20,C:\n",
        "Node,BytesReceivedPersec,BytesSentPersec,Name,PacketsOutboundErrors,PacketsReceivedErrors\nHOST,30,40,Ethernet,1,2\n",
        "Node,Name,PercentProcessorTime,ProcessId,WorkingSetSize\nHOST,svchost,5,100,4096\n",
        3600,
    )
    win = {row["name"]: row["value"] for row in windows["metrics"] if row["series"] == ""}
    assert win["cpu.used_pct"] == 22.0
    assert win["uptime.seconds"] == 3600
    assert windows["processes"][0]["name"] == "svchost"
    assert agent.host_kind() in ("linux", "windows", "aix", "vios")
    assert agent.clamp_interval(1) == 5
    payload = agent.gzip_json({"samples": [{"time": "2026-12-09T00:00:00Z"}]})
    assert payload[:2] == b"\x1f\x8b"
    config = {"live_enabled": False}
    assert agent.apply_server_live(config, {"live_enabled": True, "live_interval_seconds": 3})
    assert config["live_enabled"] is True
    assert config["live_interval_seconds"] == 5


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
