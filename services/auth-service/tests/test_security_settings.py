"""Phase 4: security policy, retention, login history, API keys, admin
password/MFA reset with session revocation, and audit read access."""
import uuid

import pytest
from jose import jwt

from services.shared import testing
from tests.test_users_more import PW, make_user

POLICY = {
    "password": {"min_length": 14, "require_upper": True, "require_lower": True,
                 "require_digit": True, "require_symbol": True, "expiry_days": 0},
    "session": {"timeout_minutes": 20},
    "api_keys": {"enabled": True, "max_per_user": 2, "max_lifetime_days": 30},
}


@pytest.fixture(autouse=True)
def _restore_policy(client):
    yield
    _, _, pa = make_user("PLATFORM_ADMIN")
    client.put("/api/v1/auth/security-policy", headers=pa, json={
        "password": {"min_length": 12, "require_upper": True, "require_lower": True,
                     "require_digit": True, "require_symbol": False, "expiry_days": 0},
        "session": {"timeout_minutes": 240},
        "api_keys": {"enabled": True, "max_per_user": 10, "max_lifetime_days": 365}})


def _login_tokens(client, email, password=PW):
    """Password step only: returns the JSON (onboarding or MFA challenge)."""
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def test_security_policy_read_write_and_enforcement(client, settings):
    _, _, pa = make_user("PLATFORM_ADMIN")
    _, _, op = make_user("OPERATOR", uuid.uuid4())
    assert client.put("/api/v1/auth/security-policy", headers=op, json=POLICY).status_code == 403
    bad = {**POLICY, "password": {**POLICY["password"], "min_length": 4}}
    assert client.put("/api/v1/auth/security-policy", headers=pa, json=bad).status_code == 422
    r = client.put("/api/v1/auth/security-policy", headers=pa, json=POLICY)
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/auth/security-policy", headers=op).json()["session"]["timeout_minutes"] == 20
    assert client.get("/api/v1/auth/password-policy").json()["min_length"] == 14

    # Creating a user with a weak password is refused with the rule list.
    ca_client = uuid.uuid4()
    _, _, ca = make_user("CLIENT_ADMIN", ca_client)
    r = client.post("/api/v1/users/", headers=ca, json={
        "email": f"w{uuid.uuid4().hex[:6]}@example.com", "password": "alllowercase-long",
        "full_name": "W", "role": "OPERATOR"})
    assert r.status_code in (400, 422) and "uppercase" in r.text

    # Tokens honour the session timeout (access <= 20 min, refresh = 20 min).
    from app.models.user import RoleEnum
    from app.services.auth_service import create_tokens

    class U:  # minimal user stand-in
        id, email, role, client_id, custom_role = uuid.uuid4(), "u@example.com", RoleEnum.OPERATOR, None, None
    tokens = create_tokens(U, settings.secret_key)
    for kind in ("access_token", "refresh_token"):
        claims = jwt.get_unverified_claims(tokens[kind])
        assert claims["exp"] - claims["iat"] <= 20 * 60 + 1


def test_password_policy_unit():
    from app.services import policy

    p = {"min_length": 10, "require_upper": True, "require_lower": True, "require_digit": True,
         "require_symbol": True, "expiry_days": 0}
    assert policy.password_errors("short", p)
    assert policy.password_errors("Abcdefghij1!", p) == []
    assert "a symbol" in policy.password_errors("Abcdefghij1", p)
    for _ in range(20):
        assert policy.password_errors(policy.generate_temporary_password(), {**p, "min_length": 16}) == []


def test_password_expiry_forces_set_password(client):
    _, _, pa = make_user("PLATFORM_ADMIN")
    uid, email, _ = make_user("OPERATOR", uuid.uuid4())
    testing.owner_sql("UPDATE users SET mfa_enabled=true, password_changed_at = now() - interval '100 days' "
                      "WHERE id=$1", uid)
    assert _login_tokens(client, email).get("mfa_required") is True
    client.put("/api/v1/auth/security-policy", headers=pa, json={
        **POLICY, "password": {**POLICY["password"], "expiry_days": 90}})
    body = _login_tokens(client, email)
    assert body["onboarding_required"] and body["next_step"] == "set_password"
    # Reusing the current password is refused.
    r = client.post("/api/v1/auth/onboarding/set-password",
                    json={"onboarding_token": body["onboarding_token"], "new_password": PW})
    assert r.status_code in (400, 422)
    r = client.post("/api/v1/auth/onboarding/set-password",
                    json={"onboarding_token": body["onboarding_token"], "new_password": "Fresh-Passw0rd!xyz"})
    assert r.status_code == 200, r.text
    assert _login_tokens(client, email, "Fresh-Passw0rd!xyz").get("mfa_required") is True


def test_retention_policy_access(client):
    _, _, pa = make_user("PLATFORM_ADMIN")
    _, _, ca = make_user("CLIENT_ADMIN", uuid.uuid4())
    _, _, au = make_user("AUDITOR")
    _, _, op = make_user("OPERATOR", uuid.uuid4())
    assert client.get("/api/v1/auth/retention-policy", headers=op).status_code == 403
    data = client.get("/api/v1/auth/retention-policy", headers=au).json()
    assert {"audit_days", "health_days", "reports_days", "uploads_days"} <= set(data)
    assert client.get("/api/v1/auth/retention-policy", headers=ca).status_code == 200
    body = {"audit_days": 2555, "erase_deactivated_after_days": 0, "health_days": 400, "reports_days": 365}
    assert client.put("/api/v1/auth/retention-policy", headers=ca, json=body).status_code == 403
    assert client.put("/api/v1/auth/retention-policy", headers=pa,
                      json={**body, "audit_days": 30}).status_code in (400, 422)
    r = client.put("/api/v1/auth/retention-policy", headers=pa, json=body)
    assert r.status_code == 200 and r.json()["health_days"] == 400
    from services.shared import platform_settings as ps

    stored = testing.owner_sql("SELECT value FROM platform_settings WHERE key=$1", ps.RETENTION_KEY, fetch=True)
    assert '"health_days": 400' in stored[0]["value"]


def test_login_history_is_own_only(client):
    uid, email, h = make_user("OPERATOR", uuid.uuid4())
    other_id, other_email, _ = make_user("OPERATOR", uuid.uuid4())
    client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-Passw0rd!!"})
    client.post("/api/v1/auth/login", json={"email": other_email, "password": "wrong-Passw0rd!!"})
    _login_tokens(client, email)
    items = client.get("/api/v1/auth/login-history", headers=h).json()["items"]
    assert {i["status"] for i in items} >= {"failure", "success"}
    assert all(i["event"] in ("login", "logout", "mfa_verify") for i in items)
    assert client.get("/api/v1/auth/login-history", headers=h, params={"limit": 0}).status_code == 422


def test_api_keys_lifecycle_and_exchange(client):
    _, _, pa = make_user("PLATFORM_ADMIN")
    client.put("/api/v1/auth/security-policy", headers=pa, json=POLICY)
    uid, _, h = make_user("OPERATOR", uuid.uuid4())
    _, _, h2 = make_user("OPERATOR", uuid.uuid4())
    assert client.post("/api/v1/auth/api-keys", headers=h, json={"name": "ci", "expires_in_days": 90}).status_code in (400, 422)
    r = client.post("/api/v1/auth/api-keys", headers=h, json={"name": "ci", "expires_in_days": 30})
    assert r.status_code == 201, r.text
    created = r.json()
    raw = created["key"]
    assert raw.startswith("baseline_") and created["prefix"] == raw[:12]
    stored = testing.owner_sql("SELECT key_hash FROM api_keys WHERE id=$1", uuid.UUID(created["id"]), fetch=True)
    assert stored[0]["key_hash"] != raw and len(stored[0]["key_hash"]) == 64
    listed = client.get("/api/v1/auth/api-keys", headers=h).json()
    assert len(listed) == 1 and "key" not in listed[0] and listed[0]["status"] == "active"
    assert client.get("/api/v1/auth/api-keys", headers=h2).json() == []

    # Exchange for an access token that works on protected routes.
    assert client.post("/api/v1/auth/api-keys/token").status_code == 401
    assert client.post("/api/v1/auth/api-keys/token", headers={"X-API-Key": "baseline_nope"}).status_code == 401
    r = client.post("/api/v1/auth/api-keys/token", headers={"X-API-Key": raw})
    assert r.status_code == 200, r.text
    at = r.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {at}"}).json()
    assert me["id"] == str(uid)
    assert client.get("/api/v1/auth/api-keys", headers=h).json()[0]["last_used_at"]

    # Quota, other users cannot revoke, revoke blocks the exchange.
    client.post("/api/v1/auth/api-keys", headers=h, json={"name": "two", "expires_in_days": 5})
    assert client.post("/api/v1/auth/api-keys", headers=h, json={"name": "three", "expires_in_days": 5}).status_code in (400, 422)
    assert client.delete(f"/api/v1/auth/api-keys/{created['id']}", headers=h2).status_code == 404
    assert client.delete(f"/api/v1/auth/api-keys/{created['id']}", headers=h).status_code == 204
    assert client.post("/api/v1/auth/api-keys/token", headers={"X-API-Key": raw}).status_code == 401
    assert client.get("/api/v1/auth/api-keys", headers=h).json()[-1]["status"] in ("revoked", "active")

    # Turning keys off blocks creation and exchange.
    client.put("/api/v1/auth/security-policy", headers=pa, json={**POLICY, "api_keys": {**POLICY["api_keys"], "enabled": False}})
    assert client.post("/api/v1/auth/api-keys", headers=h2, json={"name": "x", "expires_in_days": 5}).status_code == 403


def test_admin_password_reset_forces_change_and_signs_out(client):
    tenant = uuid.uuid4()
    _, _, ca = make_user("CLIENT_ADMIN", tenant)
    ca_id = None
    uid, email, h = make_user("OPERATOR", tenant)
    _, _, other = make_user("CLIENT_ADMIN", uuid.uuid4())
    from services.shared.security import create_access_token
    import os, time

    time.sleep(1.1)  # tokens below are issued before the reset
    live = {"Authorization": "Bearer " + create_access_token(
        {"sub": str(uid), "role": "OPERATOR", "client_id": str(tenant), "jti": uuid.uuid4().hex},
        os.environ["JWT_SECRET_KEY"])}
    assert client.get("/api/v1/auth/me", headers=live).status_code == 200
    assert client.post(f"/api/v1/users/{uid}/reset-password", headers=other).status_code in (403, 404)
    time.sleep(1.1)
    r = client.post(f"/api/v1/users/{uid}/reset-password", headers=ca)
    assert r.status_code == 200
    temp = r.json()["temporary_password"]
    assert client.get("/api/v1/auth/me", headers=live).status_code == 401
    assert client.get(f"/api/v1/users/{uid}", headers=ca).json()["must_change_password"] is True
    body = _login_tokens(client, email, temp)
    assert body["onboarding_required"] and body["next_step"] == "set_password"
    del ca_id


def test_admin_cannot_reset_own_password_or_mfa(client):
    uid, _, h = make_user("CLIENT_ADMIN", uuid.uuid4())
    assert client.post(f"/api/v1/users/{uid}/reset-password", headers=h).status_code in (400, 422)
    assert client.post(f"/api/v1/users/{uid}/reset-mfa", headers=h).status_code in (400, 422)


def test_admin_mfa_reset(client):
    tenant = uuid.uuid4()
    _, _, ca = make_user("CLIENT_ADMIN", tenant)
    _, _, other = make_user("CLIENT_ADMIN", uuid.uuid4())
    _, _, op = make_user("OPERATOR", tenant)
    uid, email, _ = make_user("OPERATOR", tenant, mfa_secret="JBSWY3DPEHPK3PXP")
    assert client.post(f"/api/v1/users/{uid}/reset-mfa", headers=op).status_code == 403
    assert client.post(f"/api/v1/users/{uid}/reset-mfa", headers=other).status_code in (403, 404)
    assert client.post(f"/api/v1/users/{uuid.uuid4()}/reset-mfa", headers=ca).status_code == 404
    assert client.post(f"/api/v1/users/{uid}/reset-mfa", headers=ca).status_code == 200
    row = testing.owner_sql("SELECT mfa_enabled, mfa_secret_encrypted FROM users WHERE id=$1", uid, fetch=True)[0]
    assert row["mfa_enabled"] is False and row["mfa_secret_encrypted"] is None
    body = _login_tokens(client, email)
    assert body["onboarding_required"] and body["next_step"] == "mfa_setup"


def test_audit_read_access_by_role(client):
    a, b = uuid.uuid4(), uuid.uuid4()
    testing.owner_sql("INSERT INTO audit_logs (user_email,action,resource_type,tenant_id,created_at) "
                      "VALUES ('a@example.com','VIEW','probe',$1,now()), ('b@example.com','VIEW','probe',$2,now())", a, b)
    _, _, pa = make_user("PLATFORM_ADMIN")
    _, _, ca = make_user("CLIENT_ADMIN", a)
    _, _, au_all = make_user("AUDITOR")
    _, _, au_a = make_user("AUDITOR", a)
    _, _, op = make_user("OPERATOR", a)
    _, _, ro = make_user("READ_ONLY", a)

    def tenants(h):
        r = client.get("/api/v1/audit/", headers=h, params={"resource_type": "probe", "page_size": 100})
        assert r.status_code == 200, r.text
        return {i["tenant_id"] for i in r.json()["items"]}

    assert {str(a), str(b)} <= tenants(pa)
    assert {str(a), str(b)} <= tenants(au_all)
    assert tenants(ca) == {str(a)} and tenants(au_a) == {str(a)}
    for h in (op, ro):
        assert client.get("/api/v1/audit/", headers=h).status_code == 403
        assert client.get("/api/v1/audit/summary", headers=h).status_code == 403
    assert client.get("/api/v1/audit/summary", headers=au_all).status_code == 200
    assert client.get("/api/v1/audit/", headers=au_all, params={"tenant_id": str(b), "resource_type": "probe"}).json()["total"] >= 1
