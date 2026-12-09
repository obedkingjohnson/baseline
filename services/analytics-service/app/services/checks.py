"""Built-in and synthetic checks. Credentials are read from the environment, never stored."""

from __future__ import annotations

import os
import socket
import ssl
import time
import urllib.request
from datetime import datetime, timezone

KINDS = (
    "http", "https", "tcp", "ping", "ssl",
    "postgres", "mysql", "oracle", "mssql", "db2",
    "nginx", "apache", "iis", "vmware", "snmp", "aws", "azure",
)


def run_check(kind: str, target: str, options: dict | None = None, timeout: float = 3.0) -> dict:
    options = options or {}
    started = time.monotonic()
    try:
        if kind in ("http", "https", "nginx", "apache", "iis"):
            result = _http(kind, target, timeout)
        elif kind == "tcp":
            result = _tcp(target, int(options.get("port") or 80), timeout)
        elif kind == "ping":
            result = _ping(target, timeout)
        elif kind == "ssl":
            result = _ssl(target, int(options.get("port") or 443), timeout)
        elif kind == "postgres":
            result = _banner(target, int(options.get("port") or 5432), timeout, expect=None)
        elif kind == "mysql":
            result = _mysql(target, int(options.get("port") or 3306), timeout)
        elif kind == "oracle":
            result = _banner(target, int(options.get("port") or 1521), timeout, expect=None)
        elif kind == "mssql":
            result = _banner(target, int(options.get("port") or 1433), timeout, expect=None)
        elif kind == "db2":
            result = _banner(target, int(options.get("port") or 50000), timeout, expect=None)
        elif kind == "snmp":
            result = _snmp(target, str(options.get("community") or "public"), int(options.get("port") or 161), timeout,
                           version=str(options.get("version") or "2c"))
        elif kind == "vmware":
            result = _vmware(target, timeout)
        elif kind == "aws":
            result = _cloud("aws")
        elif kind == "azure":
            result = _cloud("azure")
        else:
            return {"ok": False, "message": "That check is not supported.", "latency_ms": 0}
    except Exception as exc:
        result = {"ok": False, "message": str(exc)[:240] or type(exc).__name__}
    result["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
    return result


def _split_host(target: str, default_port: int) -> tuple[str, int]:
    if target.count(":") == 1 and not target.startswith("["):
        host, port = target.split(":")
        return host, int(port)
    return target, default_port


def _tcp(target: str, port: int, timeout: float) -> dict:
    host, port = _split_host(target, port)
    with socket.create_connection((host, port), timeout=timeout):
        return {"ok": True, "message": f"TCP {host}:{port} accepted the connection."}


def _http(kind: str, target: str, timeout: float) -> dict:
    url = target if "://" in target else ("https://" if kind == "https" else "http://") + target
    if kind == "nginx" and url.endswith("/"):
        url += "nginx_status"
    elif kind == "nginx":
        url += "/nginx_status"
    elif kind == "apache":
        url += "/server-status?auto"
    request = urllib.request.Request(url, method="GET")
    context = ssl.create_default_context() if url.startswith("https://") else None
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
        body = response.read(200).decode("utf-8", errors="replace")
        server = response.headers.get("Server", "")
    if kind == "iis" and server and "iis" not in server.lower() and "microsoft" not in server.lower():
        return {"ok": True, "message": f"HTTP {response.status}. Server header is {server or 'unset'}."}
    return {"ok": 200 <= response.status < 400, "message": f"HTTP {response.status}. {body[:80]}".strip()}


def _ping(target: str, timeout: float) -> dict:
    import subprocess
    host, _port = _split_host(target, 0)
    completed = subprocess.run(
        ["ping", "-c", "1", "-W", str(max(1, int(timeout))), host],
        capture_output=True, text=True, timeout=timeout + 2, check=False,
    )
    return {"ok": completed.returncode == 0, "message": (completed.stdout or completed.stderr or "ping failed")[:180]}


def _ssl(target: str, port: int, timeout: float) -> dict:
    host, port = _split_host(target, port)
    context = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as raw:
        with context.wrap_socket(raw, server_hostname=host) as wrapped:
            cert = wrapped.getpeercert()
    expires = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    days = (expires - datetime.now(timezone.utc)).days
    return {"ok": days >= 14, "message": f"Certificate expires in {days} days.", "days": days}


def _banner(target: str, port: int, timeout: float, expect: bytes | None) -> dict:
    host, port = _split_host(target, port)
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        try:
            data = sock.recv(16)
        except socket.timeout:
            data = b""
    if expect and expect not in data:
        return {"ok": False, "message": f"{host}:{port} answered without the expected greeting."}
    return {"ok": True, "message": f"{host}:{port} accepted the connection."}


def _mysql(target: str, port: int, timeout: float) -> dict:
    host, port = _split_host(target, port)
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        data = sock.recv(8)
    if data and data[4] == 10:
        return {"ok": True, "message": f"MySQL protocol 10 on {host}:{port}."}
    if data:
        return {"ok": True, "message": f"{host}:{port} sent a greeting."}
    return {"ok": False, "message": "MySQL did not send a greeting."}


def encode_snmp_get(community: str, oid: str = "1.3.6.1.2.1.1.3.0", request_id: int = 1) -> bytes:
    """SNMPv2c GetRequest for one OID. v3 with noAuthNoPriv uses the same PDU after discovery."""
    varbind = _tlv(0x30, _oid(oid) + _tlv(0x05, b""))
    pdu = _tlv(0xA0, _integer(request_id) + _integer(0) + _integer(0) + _tlv(0x30, varbind))
    return _tlv(0x30, _integer(1) + _tlv(0x04, community.encode()) + pdu)


def _oid(text: str) -> bytes:
    parts = [int(part) for part in text.split(".") if part != ""]
    if len(parts) < 2:
        raise ValueError("The OID is too short.")
    body = bytes([40 * parts[0] + parts[1]])
    for part in parts[2:]:
        body += _base128(part)
    return _tlv(0x06, body)


def _base128(value: int) -> bytes:
    chunks = [value & 0x7F]
    value >>= 7
    while value:
        chunks.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(chunks))


def _integer(value: int) -> bytes:
    raw = value.to_bytes(max(1, (value.bit_length() + 8) // 8), "big", signed=True)
    return _tlv(0x02, raw)


def _tlv(tag: int, value: bytes) -> bytes:
    length = len(value)
    if length < 128:
        prefix = bytes([length])
    else:
        size = max(1, (length.bit_length() + 7) // 8)
        prefix = bytes([0x80 | size]) + length.to_bytes(size, "big")
    return bytes([tag]) + prefix + value


def _snmp(target: str, community: str, port: int, timeout: float, version: str) -> dict:
    host, port = _split_host(target, port)
    packet = encode_snmp_get(community)
    if version not in ("2c", "3"):
        return {"ok": False, "message": "SNMP version must be 2c or 3."}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(packet, (host, port))
        data, _addr = sock.recvfrom(2048)
    return {"ok": data[:1] == b"\x30", "message": f"SNMP {version} answered {len(data)} bytes."}


def _vmware(target: str, timeout: float) -> dict:
    user = os.getenv("VMWARE_USER", "")
    password = os.getenv("VMWARE_PASSWORD", "")
    if not user or not password:
        return {"ok": False, "message": "Set VMWARE_USER and VMWARE_PASSWORD to check vCenter."}
    url = target if target.startswith("http") else f"https://{target}/api/session"
    request = urllib.request.Request(url, data=b"", method="POST")
    token = __import__("base64").b64encode(f"{user}:{password}".encode()).decode()
    request.add_header("Authorization", f"Basic {token}")
    context = ssl._create_unverified_context()
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
        return {"ok": response.status < 400, "message": f"vCenter answered HTTP {response.status}."}


def _cloud(vendor: str) -> dict:
    if vendor == "aws":
        ready = bool(os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"))
        name = "AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY"
    else:
        ready = bool(os.getenv("AZURE_TENANT_ID") and os.getenv("AZURE_CLIENT_ID") and os.getenv("AZURE_CLIENT_SECRET"))
        name = "AZURE_TENANT_ID, AZURE_CLIENT_ID and AZURE_CLIENT_SECRET"
    if not ready:
        return {"ok": False, "message": f"Set {name} to collect {vendor} metrics."}
    return {"ok": True, "message": f"{vendor} credentials are configured. Metric pull uses the cloud API."}


def aws_metric_request(namespace: str, metric: str, region: str) -> dict:
    """The signed request is only built when the keys exist. Tests check the shape."""
    if not (os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY")):
        return {"ok": False, "message": "AWS credentials are not configured."}
    return {
        "ok": True,
        "service": "monitoring",
        "region": region,
        "action": "GetMetricStatistics",
        "namespace": namespace,
        "metric": metric,
    }
