"""Discovery limits, checks, remote write, OTLP and PromQL."""

import json
import socket
import struct
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

from services.shared import testing
from app.services.checks import encode_snmp_get, run_check
from app.services.discovery import hosts_for, probe, services_from_agent
from app.services.wire import (
    apply_promql, decode_otlp_json, decode_remote_write, parse_promql, protobuf_fields,
    snappy_compress, snappy_decompress,
)

PA = testing.token("PLATFORM_ADMIN")


def test_discovery_refuses_a_wide_network_and_reads_agent_services():
    assert len(hosts_for("10.1.1.0/28")) == 14
    try:
        hosts_for("10.0.0.0/16")
    except ValueError as exc:
        assert "32" in str(exc)
    else:
        raise AssertionError("a wide network was accepted")
    opened = []

    def connect(address, timeout):
        opened.append(address)
        if address[1] != 22:
            raise OSError("closed")
        class Sock:
            def close(self):
                return None
        return Sock()

    assert probe("10.1.1.5", [22, 80], connect=connect) == [{"port": 22, "name": "ssh"}]
    assert services_from_agent({"services": [{"port": 5432, "name": "postgres"}, {"port": 0}]}) == [
        {"port": 5432, "name": "postgres"}
    ]


def test_snappy_protobuf_otlp_and_promql_round_trip():
    raw = b"cpu.used_pct keeps its name"
    assert snappy_decompress(snappy_compress(raw)) == raw
    # A one-label timeseries with one double sample, built by hand.
    label = _proto_string(1, "__name__") + _proto_string(2, "cpu.used_pct")
    sample = _fixed64(1, struct.pack("<d", 12.5)) + _varint_field(2, 1_700_000_000_000)
    series = _bytes_field(1, label) + _bytes_field(2, sample)
    request = _bytes_field(1, series)
    decoded = decode_remote_write(request)
    assert decoded[0]["name"] == "cpu.used_pct"
    assert decoded[0]["value"] == 12.5
    otlp = json.dumps({"resourceMetrics": [{"scopeMetrics": [{"metrics": [{
        "name": "mem.used_pct", "gauge": {"dataPoints": [{"asDouble": 40.0, "timeUnixNano": "1700000000000000000"}]},
    }]}]}]}).encode()
    assert decode_otlp_json(otlp)[0]["value"] == 40.0
    parsed = parse_promql('rate(cpu.used_pct{asset="a"}[5m])')
    assert parsed["func"] == "rate" and parsed["window"] == 300
    end = datetime(2026, 12, 9, tzinfo=timezone.utc)
    points = [(end - timedelta(seconds=60), 10.0), (end, 70.0)]
    assert apply_promql(parsed, points, end)[0][1] == 1.0
    assert encode_snmp_get("public")[:1] == b"\x30"
    assert protobuf_fields(request)


def test_http_and_mysql_checks_against_local_sockets():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        result = run_check("http", f"127.0.0.1:{port}", timeout=2)
        assert result["ok"] is True
    finally:
        server.shutdown()

    greeting = bytes([0, 0, 0, 4, 10])
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    mysql_port = sock.getsockname()[1]

    def serve():
        conn, _addr = sock.accept()
        conn.sendall(greeting)
        conn.close()

    threading.Thread(target=serve, daemon=True).start()
    try:
        result = run_check("mysql", "127.0.0.1", {"port": mysql_port}, timeout=2)
        assert result["ok"] is True
        assert "protocol 10" in result["message"]
    finally:
        sock.close()


def _client():
    cid = uuid.uuid4()
    testing.owner_sql(
        "INSERT INTO clients (id, name, is_active, created_at, updated_at) VALUES ($1,$2,true,now(),now())",
        cid, "Disc " + cid.hex[:6],
    )
    return str(cid)


def test_agent_discovery_approval_logs_and_prom_query(client, monkeypatch):
    cid = _client()
    stored = client.post("/api/v1/live/discovery/agent", headers=PA, json={
        "client_id": cid, "address": "10.2.2.5", "hostname": "db-1",
        "services": [{"port": 5432, "name": "postgres"}],
    })
    assert stored.status_code == 200, stored.text
    listing = client.get("/api/v1/live/discovery", headers=PA)
    host = [row for row in listing.json()["hosts"] if row["address"] == "10.2.2.5"][0]
    assert host["status"] == "pending"
    approved = client.post(f"/api/v1/live/discovery/{host['id']}/approve", headers=PA, json={"hostname": "db-1"})
    assert approved.status_code == 200, approved.text
    logged = client.post("/api/v1/live/logs", headers=PA, json={
        "client_id": cid, "source": "syslog", "severity": "warning", "message": "disk nearly full",
    })
    assert logged.status_code == 201, logged.text
    found = client.get("/api/v1/live/logs?q=nearly", headers=PA)
    assert found.json()["logs"][0]["source"] == "syslog"
    monkeypatch.setenv("REMOTE_WRITE_TOKEN", "rw-test")
    aid = approved.json()["asset_id"]
    label = _proto_string(1, "__name__") + _proto_string(2, "cpu.used_pct")
    sample = _fixed64(1, struct.pack("<d", 3.0)) + _varint_field(2, 1_700_000_000_000)
    body = _bytes_field(1, _bytes_field(1, label) + _bytes_field(2, sample))
    written = client.post("/api/v1/live/write", headers={"Authorization": "Bearer rw-test", "X-Asset-Id": aid}, content=body)
    assert written.status_code == 200, written.text
    assert written.json()["stored"] == 1
    queried = client.get("/api/v1/prom/api/v1/query", headers=PA, params={"query": "cpu.used_pct"})
    assert queried.status_code == 200, queried.text
    assert queried.json()["status"] == "success"


def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _varint_field(field: int, value: int) -> bytes:
    return _varint((field << 3) | 0) + _varint(value)


def _bytes_field(field: int, payload: bytes) -> bytes:
    return _varint((field << 3) | 2) + _varint(len(payload)) + payload


def _proto_string(field: int, text: str) -> bytes:
    return _bytes_field(field, text.encode())


def _fixed64(field: int, payload: bytes) -> bytes:
    return _varint((field << 3) | 1) + payload
