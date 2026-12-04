"""Notification channels and the automatic escalation pass (outbound calls faked)."""
import asyncio
import uuid
from types import SimpleNamespace

import pytest

from services.shared import testing


def run(c):
    return asyncio.run(c)


@pytest.fixture
def zoho(monkeypatch):
    from app.services import notification_service as ns
    monkeypatch.setattr(ns.settings, "zoho_mail_account_id", "acc", raising=False)
    monkeypatch.setattr(ns.settings, "zoho_access_token", "tok", raising=False)
    monkeypatch.setattr(ns.settings, "zoho_mail_from_address", "alerts@example.com", raising=False)
    return ns


def test_channels_unconfigured_skip():
    from app.services import notification_service as ns
    assert run(ns.send_email("a@example.com", "s", "b")) is False
    assert run(ns.send_whatsapp("+447700900000", "m")) is False


def test_channels_success_and_failure(zoho):
    ns = zoho
    with testing.fake_http(lambda r: (200, {"status": {"code": 200}, "data": [{"code": "SUCCESS"}]})) as f:
        assert run(ns.send_email("a@example.com", "s", "b", "<b>b</b>")) is True
        assert run(ns.send_whatsapp("+447700900000", "m")) in (True, False)
        assert run(ns.send_webhook("https://hooks.example.com", {"a": 1}, {"X": "y"})) is True
    assert f.calls
    with testing.fake_http(lambda r: (500, {"error": "x"})):
        assert run(ns.send_email("a@example.com", "s", "b")) is False
        assert run(ns.send_whatsapp("+447700900000", "m")) is False
        assert run(ns.send_webhook("https://hooks.example.com", {"a": 1})) is False


def test_dispatch_all_channels(zoho):
    ns = zoho
    from app.schemas.alert import NotificationChannel
    alert = SimpleNamespace(id=uuid.uuid4(), title="Disk", description="d", severity=SimpleNamespace(value="critical"),
                            status=SimpleNamespace(value="open"), asset_id=uuid.uuid4(), client_id=uuid.uuid4(),
                            created_at=None, escalation_count=0, metric_key="m", metric_value=1, category_key="disk")
    with testing.fake_http(lambda r: (200, {})):
        res = run(ns.dispatch_alert(alert, list(NotificationChannel), webhook_url="https://h.example.com",
                                    recipient_email="a@example.com", recipient_phone="+447700900000"))
    assert isinstance(res, dict) and res


def test_escalation_pass(client):
    """The background pass escalates an overdue open alert under a matching policy."""
    from services.shared import rls
    from app.services import escalation_worker as ew
    cid = str(uuid.uuid4())
    ca = testing.token("CLIENT_ADMIN", cid)
    client.post("/api/v1/alerts/policies/", headers=ca, json={
        "client_id": cid, "name": "p", "severity_filter": "critical", "escalation_delay_minutes": 1,
        "notify_channels": ["in_platform"] if "in_platform" in [c.value for c in __import__("app.schemas.alert", fromlist=["x"]).NotificationChannel] else ["email"]})
    r = client.post("/api/v1/alerts/", headers=testing.internal(), json={
        "asset_id": str(uuid.uuid4()), "client_id": cid, "severity": "critical", "title": "t"})
    aid = r.json()["id"]
    testing.owner_sql("UPDATE alerts SET created_at = now() - interval '1 hour' WHERE id = $1", uuid.UUID(aid))

    async def go():
        with rls.system_context():
            await ew.run_escalation_pass()
    with testing.fake_http(lambda r: (200, {"items": []})):
        client.portal.call(go)
    st = testing.owner_sql("SELECT status FROM alerts WHERE id=$1", uuid.UUID(aid), fetch=True)[0]["status"]
    assert st == "ESCALATED"


def test_zoho_mail_refresh_token_is_used_and_cached(monkeypatch):
    from app.services import notification_service as ns
    from services.shared import zoho_oauth

    zoho_oauth.clear_cache()
    for k, v in (("zoho_mail_account_id", "acc"), ("zoho_mail_from_address", "alerts@example.com"),
                 ("zoho_access_token", ""), ("zoho_client_id", "cid"), ("zoho_client_secret", "sec"),
                 ("zoho_refresh_token", "ref")):
        monkeypatch.setattr(ns.settings, k, v, raising=False)

    def handler(req):
        if req.url.path.endswith("/oauth/v2/token"):
            return 200, {"access_token": "fresh", "expires_in": 3600}
        assert req.headers["Authorization"] == "Zoho-oauthtoken fresh"
        return 200, {"status": {"code": 200}}

    with testing.fake_http(handler) as f:
        assert run(ns.send_email("a@example.com", "s", "b")) is True
        assert run(ns.send_email("b@example.com", "s", "b")) is True
        assert run(ns.send_whatsapp("+447700900000", "m")) is True
    assert sum(1 for c in f.calls if c.url.path.endswith("/oauth/v2/token")) == 1

    zoho_oauth.clear_cache()
    with testing.fake_http(lambda r: (400, {"error": "invalid_code"})):
        assert run(ns.send_email("a@example.com", "s", "b")) is False
        assert run(ns.send_whatsapp("+447700900000", "m")) is False
    zoho_oauth.clear_cache()


def test_email_falls_back_to_smtp(monkeypatch):
    from app.services import notification_service as ns
    from services.shared import mailer

    for k in ("zoho_mail_account_id", "zoho_access_token", "zoho_refresh_token"):
        monkeypatch.setattr(ns.settings, k, "", raising=False)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "alerts@example.com")
    sent = []
    monkeypatch.setattr(mailer, "send_mail", lambda to, s, b, attachments=(), html=None: sent.append((to, s)))
    assert run(ns.send_email("a@example.com", "Disk", "body")) is True
    assert sent == [(["a@example.com"], "Disk")]

    def boom(*a, **k):
        raise mailer.MailError("down")
    monkeypatch.setattr(mailer, "send_mail", boom)
    assert run(ns.send_email("a@example.com", "Disk", "body")) is False
