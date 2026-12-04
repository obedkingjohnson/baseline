"""SIEM export of security and audit events.

Events are formatted as ArcSight CEF, RFC 5424 syslog with a JSON body, or
plain JSON, and delivered over syslog (UDP, TCP or TLS) and/or an HTTPS
webhook (JSON array, signed with HMAC-SHA256 in ``X-SHP-Signature``).

Configuration (environment, all optional, export is off unless
``SIEM_ENABLED=true``):

  SIEM_ENABLED              true / false
  SIEM_TRANSPORTS           comma list: syslog, webhook          (syslog)
  SIEM_FORMAT               cef | json | rfc5424 (syslog only)   (cef)
  SIEM_SYSLOG_HOST          host name of the collector
  SIEM_SYSLOG_PORT          514 (udp/tcp) or 6514 (tls)
  SIEM_SYSLOG_PROTOCOL      udp | tcp | tls                      (tls)
  SIEM_SYSLOG_CA_FILE       CA bundle for tls (system store if empty)
  SIEM_WEBHOOK_URL          https://collector.example/ingest
  SIEM_WEBHOOK_SECRET       shared secret for the HMAC signature
  SIEM_BATCH_SIZE           events per poll                      (500)
  SIEM_INTERVAL_SECONDS     poll interval                        (15)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import ssl
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, List, Optional

VENDOR, PRODUCT, VERSION = "Baseline", "Baseline", "1.0"
HOSTNAME = socket.gethostname()

# Severity on the CEF 0-10 scale.
_SEVERITY = {
    "login_failed": 7, "mfa_failed": 7, "access_denied": 7, "delete": 6,
    "export": 5, "erase": 8, "update": 4, "create": 3, "login": 3, "logout": 2,
    "mfa_verify": 3, "view": 1,
}


@dataclass
class SiemConfig:
    enabled: bool = False
    transports: List[str] = field(default_factory=lambda: ["syslog"])
    format: str = "cef"
    syslog_host: str = ""
    syslog_port: int = 6514
    syslog_protocol: str = "tls"
    syslog_ca_file: str = ""
    webhook_url: str = ""
    webhook_secret: str = ""
    batch_size: int = 500
    interval_seconds: float = 15.0

    @classmethod
    def from_env(cls, env: Optional[dict] = None) -> "SiemConfig":
        e = os.environ if env is None else env
        proto = (e.get("SIEM_SYSLOG_PROTOCOL") or "tls").lower()
        cfg = cls(
            enabled=(e.get("SIEM_ENABLED", "").lower() == "true"),
            transports=[t.strip().lower() for t in (e.get("SIEM_TRANSPORTS") or "syslog").split(",") if t.strip()],
            format=(e.get("SIEM_FORMAT") or "cef").lower(),
            syslog_host=e.get("SIEM_SYSLOG_HOST", ""),
            syslog_port=int(e.get("SIEM_SYSLOG_PORT") or (6514 if proto == "tls" else 514)),
            syslog_protocol=proto,
            syslog_ca_file=e.get("SIEM_SYSLOG_CA_FILE", ""),
            webhook_url=e.get("SIEM_WEBHOOK_URL", ""),
            webhook_secret=e.get("SIEM_WEBHOOK_SECRET", ""),
            batch_size=int(e.get("SIEM_BATCH_SIZE") or 500),
            interval_seconds=float(e.get("SIEM_INTERVAL_SECONDS") or 15),
        )
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if not self.enabled:
            return
        bad = set(self.transports) - {"syslog", "webhook"}
        if bad or not self.transports:
            raise ValueError(f"SIEM_TRANSPORTS: unknown {sorted(bad)}")
        if self.format not in ("cef", "json", "rfc5424"):
            raise ValueError("SIEM_FORMAT must be cef, json or rfc5424")
        if "syslog" in self.transports:
            if not self.syslog_host:
                raise ValueError("SIEM_SYSLOG_HOST is required for syslog export")
            if self.syslog_protocol not in ("udp", "tcp", "tls"):
                raise ValueError("SIEM_SYSLOG_PROTOCOL must be udp, tcp or tls")
        if "webhook" in self.transports:
            if not self.webhook_url.startswith("https://") and not self.webhook_url.startswith("http://localhost"):
                raise ValueError("SIEM_WEBHOOK_URL must be https")
            if not self.webhook_secret:
                raise ValueError("SIEM_WEBHOOK_SECRET is required for webhook export")


# ---------------------------------------------------------------------------
# Normalised event
# ---------------------------------------------------------------------------

def normalise(row: Any) -> dict:
    """Audit row (object or mapping) to a flat SIEM event."""
    g = (lambda k: row.get(k)) if isinstance(row, dict) else (lambda k: getattr(row, k, None))
    action = g("action")
    action = getattr(action, "value", action)
    details = g("details") or {}
    status = str(details.get("outcome") or details.get("status") or "").lower()
    outcome = "failure" if status in ("failure", "failed", "denied") or details.get("success") is False \
        else "success"
    when = g("created_at") or datetime.now(timezone.utc)
    kind = str(action or "event")
    if kind == "login" and outcome == "failure":
        kind = "login_failed"
    return {
        "id": g("id"),
        "time": when.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "action": kind,
        "outcome": outcome,
        "severity": _SEVERITY.get(kind, 3),
        "user_id": str(g("user_id")) if g("user_id") else None,
        "user_email": g("user_email"),
        "tenant_id": str(g("tenant_id")) if g("tenant_id") else None,
        "resource_type": g("resource_type"),
        "resource_id": g("resource_id"),
        "src_ip": g("ip_address"),
        "user_agent": g("user_agent"),
        "details": details,
    }


# ---------------------------------------------------------------------------
# Formats
# ---------------------------------------------------------------------------

def _cef_header(v: Any) -> str:
    return str(v).replace("\\", "\\\\").replace("|", "\\|")


def _cef_ext(v: Any) -> str:
    return (str(v).replace("\\", "\\\\").replace("=", "\\=")
            .replace("\r", "\\r").replace("\n", "\\n"))


def to_cef(ev: dict) -> str:
    ext = {
        "rt": ev["time"], "act": ev["action"], "outcome": ev["outcome"],
        "suser": ev.get("user_email"), "suid": ev.get("user_id"), "src": ev.get("src_ip"),
        "requestClientApplication": ev.get("user_agent"),
        "cs1Label": "tenantId", "cs1": ev.get("tenant_id"),
        "cs2Label": "resourceType", "cs2": ev.get("resource_type"),
        "cs3Label": "resourceId", "cs3": ev.get("resource_id"),
        "externalId": ev.get("id"),
    }
    body = " ".join(f"{k}={_cef_ext(v)}" for k, v in ext.items() if v not in (None, ""))
    return "CEF:0|{}|{}|{}|{}|{}|{}|{}".format(
        _cef_header(VENDOR), _cef_header(PRODUCT), _cef_header(VERSION),
        _cef_header(ev["action"]), _cef_header(f"Baseline {ev['action']}"),
        ev["severity"], body)


def to_json(ev: dict) -> str:
    return json.dumps(ev, default=str, separators=(",", ":"), sort_keys=True)


def syslog_line(ev: dict, fmt: str) -> str:
    """RFC 5424 frame; facility authpriv (10), severity mapped from CEF."""
    sev = 2 if ev["severity"] >= 8 else 4 if ev["severity"] >= 6 else 5 if ev["severity"] >= 4 else 6
    pri = 10 * 8 + sev
    msg = to_cef(ev) if fmt == "cef" else to_json(ev)
    return f"<{pri}>1 {ev['time']} {HOSTNAME} baseline - {ev['action']} - {msg}"


# ---------------------------------------------------------------------------
# Transports
# ---------------------------------------------------------------------------

class SyslogSender:
    def __init__(self, cfg: SiemConfig, connect: Optional[Callable] = None):
        self.cfg = cfg
        self._connect = connect

    def _socket(self):
        if self._connect:
            return self._connect(self.cfg)
        c = self.cfg
        if c.syslog_protocol == "udp":
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((c.syslog_host, c.syslog_port))
            return s
        s = socket.create_connection((c.syslog_host, c.syslog_port), timeout=10)
        if c.syslog_protocol == "tls":
            ctx = ssl.create_default_context(cafile=c.syslog_ca_file or None)
            s = ctx.wrap_socket(s, server_hostname=c.syslog_host)
        return s

    def send(self, events: Iterable[dict]) -> int:
        lines = [syslog_line(ev, self.cfg.format).encode() for ev in events]
        if not lines:
            return 0
        s = self._socket()
        try:
            for ln in lines:
                if self.cfg.syslog_protocol == "udp":
                    s.send(ln[:8192])
                else:  # RFC 6587 octet counting
                    s.sendall(str(len(ln)).encode() + b" " + ln)
        finally:
            s.close()
        return len(lines)


def sign(secret: str, body: bytes, ts: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()


class WebhookSender:
    def __init__(self, cfg: SiemConfig, post: Optional[Callable] = None):
        self.cfg = cfg
        self._post = post

    def send(self, events: Iterable[dict]) -> int:
        events = list(events)
        if not events:
            return 0
        body = json.dumps(events, default=str, separators=(",", ":")).encode()
        ts = str(int(datetime.now(timezone.utc).timestamp()))
        headers = {"Content-Type": "application/json", "X-SHP-Timestamp": ts,
                   "X-SHP-Signature": sign(self.cfg.webhook_secret, body, ts)}
        if self._post:
            status = self._post(self.cfg.webhook_url, body, headers)
        else:
            import httpx

            status = httpx.post(self.cfg.webhook_url, content=body, headers=headers, timeout=15).status_code
        if not 200 <= int(status) < 300:
            raise RuntimeError(f"SIEM webhook returned {status}")
        return len(events)


def senders(cfg: SiemConfig) -> list:
    out = []
    if "syslog" in cfg.transports:
        out.append(SyslogSender(cfg))
    if "webhook" in cfg.transports:
        out.append(WebhookSender(cfg))
    return out


def deliver(cfg: SiemConfig, rows: Iterable[Any], targets: Optional[list] = None) -> int:
    """Send one batch to every configured target. Raises if any target fails,
    so the caller keeps its cursor and retries the same batch."""
    events = [normalise(r) for r in rows]
    for t in (targets if targets is not None else senders(cfg)):
        t.send(events)
    return len(events)
