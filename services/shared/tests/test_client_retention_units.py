"""Unit checks for the client data retention helpers."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services.shared import client_retention, token_denylist


def test_retention_days_default_and_override(monkeypatch):
    monkeypatch.delenv("CLIENT_RETENTION_DAYS", raising=False)
    assert client_retention._retention_days() == 60
    monkeypatch.setenv("CLIENT_RETENTION_DAYS", "30")
    assert client_retention._retention_days() == 30


def test_purge_after_and_key():
    start = datetime(2026, 12, 10, tzinfo=timezone.utc)
    assert client_retention.purge_after(start) == start + timedelta(days=client_retention.RETENTION_DAYS)
    assert client_retention.deactivated_key("abc") == "auth:client_deactivated:abc"


def test_purge_steps_end_with_the_client_row():
    tables = [t for t, _ in client_retention.PURGE_STEPS]
    assert tables[-1] == "clients"
    assert tables.index("scripts") < tables.index("clients")
    assert tables.index("alert_timeline") < tables.index("alerts")
    assert tables.index("system_groups") < tables.index("business_units")
    assert "audit_logs" not in tables


class _FakeRedis:
    def __init__(self, keys=()):
        self.keys = set(keys)

    async def exists(self, key):
        return key in self.keys

    async def get(self, key):
        return None


@pytest.mark.asyncio
async def test_is_revoked_checks_the_client_flag(monkeypatch):
    fake = _FakeRedis({client_retention.deactivated_key("c1")})
    monkeypatch.setattr(token_denylist, "_client", lambda url: fake)
    settings = SimpleNamespace(session_redis_url="redis://x")
    assert await token_denylist.is_revoked(settings, "j1", "u1", 1.0, client_id="c1") is True
    assert await token_denylist.is_revoked(settings, "j1", "u1", 1.0, client_id="c2") is False
    assert await token_denylist.is_revoked(settings, "j1", "u1", 1.0) is False


@pytest.mark.asyncio
async def test_mark_and_clear_flag():
    class R:
        def __init__(self):
            self.store = {}

        async def set(self, key, value):
            self.store[key] = value

        async def delete(self, key):
            self.store.pop(key, None)

    r = R()
    await client_retention.mark_deactivated(r, "c1")
    assert client_retention.deactivated_key("c1") in r.store
    await client_retention.clear_deactivated(r, "c1")
    assert r.store == {}
