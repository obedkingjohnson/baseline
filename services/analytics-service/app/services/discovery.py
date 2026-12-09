"""Host and service discovery. A scan is capped so one request cannot walk a large network."""

from __future__ import annotations

import ipaddress
import socket

COMMON_PORTS = {
    22: "ssh",
    80: "http",
    443: "https",
    3306: "mysql",
    5432: "postgres",
    1521: "oracle",
    1433: "mssql",
    50000: "db2",
    161: "snmp",
}
MAX_HOSTS = 32


def hosts_for(cidr: str) -> list[str]:
    try:
        network = ipaddress.ip_network(cidr, strict=False)
    except ValueError as exc:
        raise ValueError("Enter a network such as 10.0.0.0/28.") from exc
    hosts = [str(host) for host in network.hosts()] or [str(network.network_address)]
    if len(hosts) > MAX_HOSTS:
        raise ValueError(f"A discovery scan can cover {MAX_HOSTS} addresses. Use a smaller network.")
    return hosts


def probe(address: str, ports: list[int] | None = None, timeout: float = 0.3,
          connect=None) -> list[dict]:
    """Open TCP ports on one address. ``connect`` is injectable for tests."""
    connect = connect or socket.create_connection
    found = []
    for port in ports or list(COMMON_PORTS):
        try:
            sock = connect((address, port), timeout)
        except OSError:
            continue
        try:
            sock.close()
        except Exception:
            pass
        found.append({"port": port, "name": COMMON_PORTS.get(port, "tcp")})
    return found


def services_from_agent(payload: dict) -> list[dict]:
    """The always-on agent can report listeners it can see without a network scan."""
    services = []
    for row in (payload.get("services") or [])[:40]:
        if not isinstance(row, dict):
            continue
        try:
            port = int(row.get("port") or 0)
        except (TypeError, ValueError):
            continue
        if port <= 0 or port > 65535:
            continue
        services.append({"port": port, "name": str(row.get("name") or "tcp")[:32]})
    return services
