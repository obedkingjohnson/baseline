"""Effective mode: automation is off unless a client or asset opts in."""

from services.shared.collection import accepts_automation, effective_mode, hash_secret, secrets_match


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


def test_secret_hash_does_not_echo_the_token():
    raw = "bl_enr_example"
    stored = hash_secret(raw)
    assert stored != raw
    assert secrets_match(stored, raw)
    assert not secrets_match(stored, raw + "x")
