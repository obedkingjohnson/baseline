"""Effective mode: automation is off unless a client or asset opts in."""

from datetime import datetime, timedelta, timezone

from services.shared.collection import (
    accepts_automation,
    agent_online,
    clamp_live_interval,
    effective_live,
    effective_mode,
    hash_secret,
    secrets_match,
)


def test_inherit_uses_the_client_and_off_is_the_default():
    assert effective_mode(None, None) == "off"
    assert effective_mode("off", "inherit") == "off"
    assert effective_mode("scheduled", "inherit") == "scheduled"
    assert effective_mode("always_on", None) == "always_on"
    assert effective_mode("scheduled", "off") == "off"
    assert effective_mode("off", "always_on") == "always_on"
    assert effective_mode("nope", "nope") == "off"


def test_only_the_matching_automated_mode_is_accepted():
    assert accepts_automation("scheduled", "inherit", "scheduled")
    assert not accepts_automation("scheduled", "inherit", "always_on")
    assert not accepts_automation("off", "inherit", "scheduled")
    assert not accepts_automation("scheduled", "off", "scheduled")
    assert accepts_automation("off", "always_on", "always_on")
    assert not accepts_automation("always_on", "inherit", "manual")


def test_live_monitoring_is_opt_in_and_the_interval_stays_in_range():
    assert effective_live(False, None) is False
    assert effective_live(False, "inherit") is False
    assert effective_live(True, "inherit") is True
    assert effective_live(False, "on") is True
    assert effective_live(True, "off") is False
    assert effective_live(True, "nope") is True
    assert clamp_live_interval(None) == 15
    assert clamp_live_interval("2") == 5
    assert clamp_live_interval(9000) == 3600
    assert clamp_live_interval("30") == 30
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    assert agent_online(None, live=True, interval_seconds=15, stale_after_seconds=7200, now=now) is False
    assert agent_online(now - timedelta(seconds=20), live=True, interval_seconds=15, stale_after_seconds=7200, now=now)
    assert not agent_online(now - timedelta(seconds=200), live=True, interval_seconds=15, stale_after_seconds=7200, now=now)
    assert agent_online(now - timedelta(hours=1), live=False, interval_seconds=15, stale_after_seconds=7200, now=now)
    assert not agent_online(now - timedelta(hours=3), live=False, interval_seconds=15, stale_after_seconds=7200, now=now)


def test_secret_hash_does_not_echo_the_token():
    raw = "bl_enr_example"
    stored = hash_secret(raw)
    assert stored != raw
    assert secrets_match(stored, raw)
    assert not secrets_match(stored, raw + "x")
