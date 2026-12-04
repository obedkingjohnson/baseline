import json
import socket
import threading
from datetime import datetime, timezone

import pytest

from services.shared import siem

ROW = {"id": 7, "action": "login", "details": {"status": "failure", "reason": "bad|pw=x\nnext"},
       "created_at": datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc), "user_email": "a@b.c",
       "tenant_id": "t1", "ip_address": "10.0.0.1", "user_id": None, "resource_type": "user",
       "resource_id": None, "user_agent": "UA"}


def test_config_defaults_and_validation():
    assert siem.SiemConfig.from_env({}).enabled is False
    c = siem.SiemConfig.from_env({"SIEM_ENABLED": "true", "SIEM_SYSLOG_HOST": "h", "SIEM_SYSLOG_PROTOCOL": "tls"})
    assert c.syslog_port == 6514 and c.format == "cef"
    for bad in ({"SIEM_TRANSPORTS": "ftp"}, {"SIEM_FORMAT": "xml", "SIEM_SYSLOG_HOST": "h"},
                {}, {"SIEM_SYSLOG_HOST": "h", "SIEM_SYSLOG_PROTOCOL": "smoke"},
                {"SIEM_TRANSPORTS": "webhook", "SIEM_WEBHOOK_URL": "http://x", "SIEM_WEBHOOK_SECRET": "s"},
                {"SIEM_TRANSPORTS": "webhook", "SIEM_WEBHOOK_URL": "https://x"}):
        with pytest.raises(ValueError):
            siem.SiemConfig.from_env({"SIEM_ENABLED": "true", **bad})


def test_normalise_and_cef_escaping():
    ev = siem.normalise(ROW)
    assert ev["action"] == "login_failed" and ev["outcome"] == "failure" and ev["severity"] == 7
    assert ev["time"] == "2026-10-13T12:00:00Z"
    cef = siem.to_cef({**ev, "user_email": "x=y\nz", "action": "a|b"})
    assert cef.startswith("CEF:0|Baseline|Baseline|1.0|a\\|b|")
    assert "suser=x\\=y\\nz" in cef and "externalId=7" in cef and "cs1=t1" in cef
    class Obj:
        id, action, details, created_at = 1, type("A", (), {"value": "delete"})(), None, None
        user_id = tenant_id = user_email = resource_type = resource_id = ip_address = user_agent = None
    ev2 = siem.normalise(Obj())
    assert ev2["action"] == "delete" and ev2["outcome"] == "success" and ev2["severity"] == 6


def test_syslog_line_formats():
    ev = siem.normalise(ROW)
    line = siem.syslog_line(ev, "cef")
    assert line.startswith("<84>1 2026-10-13T12:00:00Z ") and "CEF:0|" in line
    assert json.loads(siem.syslog_line(ev, "json").split(" - ", 2)[2])["id"] == 7
    assert siem.syslog_line({**ev, "severity": 9}, "rfc5424").startswith("<82>")
    assert siem.syslog_line({**ev, "severity": 1}, "cef").startswith("<86>")


def _tcp_server():
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
    got = []

    def run():
        c, _ = srv.accept(); buf = b""
        while chunk := c.recv(65536):
            buf += chunk
        got.append(buf); c.close(); srv.close()
    t = threading.Thread(target=run); t.start()
    return srv.getsockname()[1], got, t


def test_syslog_tcp_octet_counting():
    port, got, t = _tcp_server()
    cfg = siem.SiemConfig(enabled=True, syslog_host="127.0.0.1", syslog_port=port, syslog_protocol="tcp")
    assert siem.deliver(cfg, [ROW, {**ROW, "id": 8}]) == 2
    t.join(5)
    data = got[0].decode()
    n, rest = data.split(" ", 1)
    assert len(rest[: int(n)].encode()) == int(n) and rest.count("CEF:0|") == 2


def test_syslog_udp():
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); srv.bind(("127.0.0.1", 0)); srv.settimeout(5)
    cfg = siem.SiemConfig(enabled=True, syslog_host="127.0.0.1", syslog_port=srv.getsockname()[1],
                          syslog_protocol="udp", format="json")
    siem.SyslogSender(cfg).send([siem.normalise(ROW)])
    assert b'"action":"login_failed"' in srv.recv(9000)
    srv.close()
    assert siem.SyslogSender(cfg).send([]) == 0


def test_webhook_signed_and_failure_raises():
    seen = {}

    def post(url, body, headers):
        seen.update(url=url, body=body, headers=headers)
        return 202
    cfg = siem.SiemConfig(enabled=True, transports=["webhook"], webhook_url="https://siem.example/in",
                          webhook_secret="k")
    assert siem.WebhookSender(cfg, post).send([siem.normalise(ROW)]) == 1
    h = seen["headers"]
    assert h["X-SHP-Signature"] == siem.sign("k", seen["body"], h["X-SHP-Timestamp"])
    assert json.loads(seen["body"])[0]["id"] == 7
    with pytest.raises(RuntimeError):
        siem.WebhookSender(cfg, lambda *a: 500).send([siem.normalise(ROW)])
    assert siem.WebhookSender(cfg, post).send([]) == 0
    assert [type(s).__name__ for s in siem.senders(siem.SiemConfig(transports=["syslog", "webhook"]))] == \
        ["SyslogSender", "WebhookSender"]


def test_tls_socket_uses_ssl(monkeypatch):
    made = {}

    class Ctx:
        def wrap_socket(self, s, server_hostname):
            made["sni"] = server_hostname
            return s
    monkeypatch.setattr(siem.ssl, "create_default_context", lambda cafile=None: Ctx())
    port, got, t = _tcp_server()
    cfg = siem.SiemConfig(enabled=True, syslog_host="127.0.0.1", syslog_port=port, syslog_protocol="tls")
    siem.SyslogSender(cfg).send([siem.normalise(ROW)])
    t.join(5)
    assert made["sni"] == "127.0.0.1" and b"CEF:0|" in got[0]
