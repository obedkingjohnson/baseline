"""Broader coverage of user management, profile, MFA and SSO paths."""
import uuid
from unittest import mock

import pyotp
import pytest

from services.shared import testing
from services.shared.security import hash_password

PW = "Str0ng-" + uuid.uuid4().hex


def make_user(role="CLIENT_ADMIN", client_id=None, mfa_secret=None, active=True):
    from app.services.auth_service import encrypt_mfa_secret

    uid = uuid.uuid4()
    email = f"{role.lower()}-{uid.hex[:8]}@example.com"
    enc = encrypt_mfa_secret(mfa_secret) if mfa_secret else None
    testing.owner_sql(
        "INSERT INTO users (id,email,hashed_password,must_change_password,full_name,role,client_id,"
        "mfa_secret_encrypted,mfa_enabled,is_active,created_at,updated_at) VALUES "
        "($1,$2,$3,false,'T',$4,$5,$6,$7,$8,now(),now())",
        uid, email, hash_password(PW), role, client_id, enc, bool(mfa_secret), active)
    return uid, email, testing.token(role, client_id, sub=str(uid))


@pytest.fixture(scope="module")
def tenants():
    return uuid.uuid4(), uuid.uuid4()


def test_platform_admin_full_user_lifecycle(client, tenants):
    a, _ = tenants
    _, _, h = make_user("PLATFORM_ADMIN")
    r = client.post("/api/v1/users/", headers=h, json={
        "email": "New.User@example.com", "password": PW, "full_name": "N", "role": "OPERATOR",
        "client_id": str(a)})
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    r = client.post("/api/v1/users/", headers=h, json={
        "email": "new.user@example.com", "password": PW, "full_name": "N", "role": "OPERATOR",
        "client_id": str(a)})
    assert r.status_code in (400, 409, 422)
    assert client.get("/api/v1/users/", headers=h, params={"page_size": 5}).json()["total"] >= 1
    assert client.get(f"/api/v1/users/{uid}", headers=h).status_code == 200
    assert client.get(f"/api/v1/users/{uuid.uuid4()}", headers=h).status_code == 404
    r = client.put(f"/api/v1/users/{uid}", headers=h, json={
        "full_name": "M", "phone": "+441234", "job_title": "Ops", "role": "READ_ONLY",
        "is_active": True, "client_id": str(a)})
    assert r.status_code == 200 and r.json()["role"] == "READ_ONLY"
    perms = client.get(f"/api/v1/users/{uid}/permissions", headers=h).json()
    assert perms["role"] == "READ_ONLY" and perms["permissions"]["all_tenants"] is False
    r = client.post(f"/api/v1/users/{uid}/reset-password", headers=h)
    assert r.status_code == 200 and r.json()["temporary_password"]
    assert client.get("/api/v1/users/roles", headers=h).json()["roles"]
    assert client.delete(f"/api/v1/users/{uid}", headers=h).status_code == 204
    for verb, path in (("get", ""), ("put", ""), ("delete", ""), ("post", "/reset-password"),
                       ("get", "/permissions")):
        kw = {"json": {}} if verb == "put" else {}
        assert getattr(client, verb)(f"/api/v1/users/{uid}{path}", headers=h, **kw).status_code == 404


def test_client_admin_restrictions(client, tenants):
    a, b = tenants
    _, _, h = make_user("CLIENT_ADMIN", a)
    other, _, _ = make_user("OPERATOR", b)
    padmin, _, _ = make_user("PLATFORM_ADMIN")
    r = client.post("/api/v1/users/", headers=h, json={
        "email": f"x{uuid.uuid4().hex[:6]}@example.com", "password": PW, "full_name": "X",
        "role": "OPERATOR", "client_id": str(b)})
    assert r.status_code == 403
    r = client.post("/api/v1/users/", headers=h, json={
        "email": f"x{uuid.uuid4().hex[:6]}@example.com", "password": PW, "full_name": "X",
        "role": "PLATFORM_ADMIN"})
    assert r.status_code == 403
    r = client.post("/api/v1/users/", headers=h, json={
        "email": f"x{uuid.uuid4().hex[:6]}@example.com", "password": PW, "full_name": "X",
        "role": "OPERATOR"})
    assert r.status_code == 201 and r.json()["client_id"] == str(a)
    mine = r.json()["id"]
    # Other tenant's user and platform admins are invisible (RLS) or forbidden.
    for uid in (other, padmin):
        assert client.get(f"/api/v1/users/{uid}", headers=h).status_code in (403, 404)
        assert client.put(f"/api/v1/users/{uid}", headers=h, json={"full_name": "z"}).status_code in (403, 404)
        assert client.delete(f"/api/v1/users/{uid}", headers=h).status_code in (403, 404)
        assert client.post(f"/api/v1/users/{uid}/reset-password", headers=h).status_code in (403, 404)
        assert client.get(f"/api/v1/users/{uid}/permissions", headers=h).status_code in (403, 404)
    assert client.put(f"/api/v1/users/{mine}", headers=h, json={"role": "PLATFORM_ADMIN"}).status_code == 403
    assert client.put(f"/api/v1/users/{mine}", headers=h, json={"client_id": str(b)}).status_code == 403
    items = client.get("/api/v1/users/", headers=h).json()["items"]
    assert items and all(u["client_id"] == str(a) for u in items)


def test_operator_cannot_manage_and_tenantless_sees_nothing(client):
    _, _, h = make_user("OPERATOR", uuid.uuid4())
    assert client.post("/api/v1/users/", headers=h, json={}).status_code in (403, 422)
    _, _, h2 = make_user("READ_ONLY", None)
    # A tenant-less non-admin is not visible under RLS at all, so it cannot authenticate.
    assert client.get("/api/v1/users/", headers=h2).status_code == 401


def test_profile_update(client):
    uid, _, h = make_user("OPERATOR", uuid.uuid4())
    r = client.patch(f"/api/v1/users/{uid}/profile", headers=h,
                     json={"full_name": "Me", "phone": "1", "job_title": "Eng"})
    assert r.status_code == 200 and r.json()["full_name"] == "Me"
    assert client.patch(f"/api/v1/users/{uuid.uuid4()}/profile", headers=h, json={}).status_code == 403


def test_token_edge_cases(client):
    uid, _, h = make_user("OPERATOR", uuid.uuid4())
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    bad_role = testing.token("CLIENT_ADMIN", None, sub=str(uid))
    assert client.get("/api/v1/auth/me", headers=bad_role).status_code == 401
    assert client.get("/api/v1/auth/me", headers=testing.token(sub="not-a-uuid")).status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    refresh = testing.token("OPERATOR", sub=str(uid), type="refresh")
    assert client.get("/api/v1/auth/me", headers=refresh).status_code == 401
    iuid, _, ih = make_user("OPERATOR", None, active=False)
    assert client.get("/api/v1/auth/me", headers=ih).status_code == 401


def test_self_service_password_and_mfa(client):
    uid, email, h = make_user("OPERATOR", uuid.uuid4())
    assert client.put("/api/v1/auth/change-password", headers=h,
                      json={"old_password": "wrong-pass-123456", "new_password": PW + "x"}).status_code == 422
    r = client.put("/api/v1/auth/change-password", headers=h,
                   json={"old_password": PW, "new_password": PW + "x"})
    assert r.status_code == 200
    # The old token (any other session) is signed out; the new one works.
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    pw = PW + "x"
    assert client.post("/api/v1/auth/mfa/verify-setup", headers=h, json={"totp_code": "123456"}).status_code in (400, 422)
    r = client.post("/api/v1/auth/mfa/setup", headers=h)
    assert r.status_code == 200
    totp = pyotp.TOTP(r.json()["secret"])
    assert client.post("/api/v1/auth/mfa/verify-setup", headers=h, json={"totp_code": "000000"}).status_code == 422
    code = totp.now()
    assert client.post("/api/v1/auth/mfa/verify-setup", headers=h, json={"totp_code": code}).status_code == 204
    assert client.post("/api/v1/auth/mfa/setup", headers=h).status_code in (400, 422)
    assert client.post("/api/v1/auth/mfa/disable", headers=h,
                       json={"password": "bad-password-1234", "totp_code": code}).status_code == 422
    assert client.post("/api/v1/auth/mfa/disable", headers=h,
                       json={"password": pw, "totp_code": "000000"}).status_code == 422
    assert client.post("/api/v1/auth/mfa/disable", headers=h,
                       json={"password": pw, "totp_code": totp.now()}).status_code == 204


def test_login_paths_for_onboarded_user(client):
    secret = pyotp.random_base32()
    uid, email, _ = make_user("OPERATOR", uuid.uuid4(), mfa_secret=secret)
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200 and r.json()["mfa_required"]
    tt = r.json()["temp_token"]
    assert client.post("/api/v1/auth/mfa", json={"temp_token": tt, "totp_code": "000000"}).status_code == 401
    assert client.post("/api/v1/auth/mfa", json={"temp_token": "junk", "totp_code": "000000"}).status_code == 401
    r = client.post("/api/v1/auth/mfa", json={"temp_token": tt, "totp_code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200
    assert r.json()["refresh_token"] is None  # moved to the httpOnly cookie
    rt = client.cookies.get("baseline_rt")
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": "junk"}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": r.json()["access_token"]}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt}).status_code == 200


def test_sso_callback_full_flow(client):
    secret = pyotp.random_base32()
    _, email, _ = make_user("OPERATOR", uuid.uuid4(), mfa_secret=secret)
    r = client.get("/api/v1/auth/microsoft/login", follow_redirects=False)
    state = r.cookies.get("baseline_sso_state") or client.cookies.get("baseline_sso_state")
    assert state

    class Resp:
        def __init__(self, code, body): self.status_code, self._b = code, body
        def json(self): return self._b

    async def post(*a, **k): return Resp(200, {"access_token": "ms"})
    profiles = iter([Resp(200, {"mail": email}), Resp(500, {}), Resp(200, {}),
                     Resp(200, {"mail": "nobody@example.com"})])
    async def get(*a, **k): return next(profiles)

    with mock.patch("httpx.AsyncClient.post", post), mock.patch("httpx.AsyncClient.get", get):
        r = client.get("/api/v1/auth/microsoft/callback", params={"code": "c", "state": state},
                       cookies={"baseline_sso_state": state}, follow_redirects=False)
        loc = r.headers["location"]
        assert "sso-callback?code=" in loc
        one = loc.split("code=")[1]
        assert client.post("/api/v1/auth/sso/exchange", json={"code": one}).json()["kind"] == "mfa"
        for expected in ("sso_profile_fetch_failed", "sso_no_email", "unauthorized"):
            client.cookies.clear()
            r = client.get("/api/v1/auth/microsoft/login", follow_redirects=False)
            st = r.cookies.get("baseline_sso_state")
            r = client.get("/api/v1/auth/microsoft/callback", params={"code": "c", "state": st},
                           cookies={"baseline_sso_state": st}, follow_redirects=False)
            assert expected in r.headers["location"]

    async def bad_post(*a, **k): return Resp(400, {})
    client.cookies.clear()
    st = client.get("/api/v1/auth/microsoft/login", follow_redirects=False).cookies.get("baseline_sso_state")
    with mock.patch("httpx.AsyncClient.post", bad_post):
        r = client.get("/api/v1/auth/microsoft/callback", params={"code": "c", "state": st},
                       cookies={"baseline_sso_state": st}, follow_redirects=False)
    assert "sso_token_exchange_failed" in r.headers["location"]
    r = client.get("/api/v1/auth/microsoft/callback", params={"error": "x"}, follow_redirects=False)
    assert "sso_cancelled" in r.headers["location"]
    r = client.get("/api/v1/auth/microsoft/callback", params={"code": "c", "state": "nope"},
                   cookies={"baseline_sso_state": "nope"}, follow_redirects=False)
    assert "sso_invalid_state" in r.headers["location"]


def test_audit_filters_and_summary(client):
    _, _, h = make_user("PLATFORM_ADMIN")
    for params in ({}, {"action": "LOGIN"}, {"resource_type": "user"}, {"user_email": "a"},
                   {"start_date": "2020-01-01T00:00:00Z", "end_date": "2099-01-01T00:00:00Z"},
                   {"status": "success"}, {"search": "x"}, {"tenant_id": str(uuid.uuid4())}):
        assert client.get("/api/v1/audit/", headers=h, params=params).status_code in (200, 422)
    assert client.get("/api/v1/audit/summary", headers=h).status_code == 200
    _, _, ch = make_user("AUDITOR", uuid.uuid4())
    assert client.get("/api/v1/audit/", headers=ch).status_code in (200, 403)
    assert client.get("/api/v1/audit/summary", headers=ch).status_code in (200, 403)
    _, _, th = make_user("READ_ONLY", None)
    assert client.get("/api/v1/audit/", headers=th).status_code == 401
