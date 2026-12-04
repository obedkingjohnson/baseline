"""Refresh token lives in an httpOnly, Secure, SameSite=Strict cookie."""
import uuid

import pyotp

from tests.test_users_more import PW, make_user  # noqa: F401

XHR = {"X-Requested-With": "XMLHttpRequest"}


def _mfa_login(client):
    secret = pyotp.random_base32()
    _, email, _ = make_user("OPERATOR", uuid.uuid4(), mfa_secret=secret)
    tt = client.post("/api/v1/auth/login", json={"email": email, "password": PW}).json()["temp_token"]
    return client.post("/api/v1/auth/mfa", json={"temp_token": tt, "totp_code": pyotp.TOTP(secret).now()})


def test_cookie_flags_and_body_stripped(client):
    client.cookies.clear()
    r = _mfa_login(client)
    assert r.status_code == 200 and r.json()["refresh_token"] is None and r.json()["access_token"]
    sc = r.headers["set-cookie"].lower()
    for flag in ("baseline_rt=", "httponly", "secure", "samesite=strict", "path=/api/v1/auth", "max-age="):
        assert flag in sc, flag


def test_cookie_refresh_needs_csrf_header_and_rotates(client):
    client.cookies.clear()
    _mfa_login(client)
    first = client.cookies.get("baseline_rt")
    r = client.post("/api/v1/auth/refresh")  # no X-Requested-With
    assert r.status_code == 403 and "baseline_rt" not in r.headers.get("set-cookie", "")
    client.cookies.set("baseline_rt", first, domain="testserver.local", path="/api/v1/auth")
    r = client.post("/api/v1/auth/refresh", headers=XHR)
    assert r.status_code == 200 and r.json()["refresh_token"] is None
    second = r.cookies.get("baseline_rt")
    assert second and second != first
    # the old one is single use
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": first}).status_code == 401


def test_logout_clears_cookie_and_revokes(client):
    client.cookies.clear()
    r = _mfa_login(client)
    rt = client.cookies.get("baseline_rt")
    h = {"Authorization": f"Bearer {r.json()['access_token']}", **XHR}
    out = client.post("/api/v1/auth/logout", headers=h)
    assert out.status_code in (200, 204)
    assert 'baseline_rt=""' in out.headers.get("set-cookie", "") or "max-age=0" in out.headers.get("set-cookie", "").lower()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt}).status_code == 401


def test_body_mode_for_api_clients(client, monkeypatch):
    monkeypatch.setenv("AUTH_REFRESH_TOKEN_IN_BODY", "true")
    client.cookies.clear()
    r = _mfa_login(client)
    assert r.json()["refresh_token"] and "baseline_rt=" in r.headers["set-cookie"]
