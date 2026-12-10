import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pyotp

SERVICE = Path(__file__).resolve().parents[1]
ADMIN_EMAIL = "admin@example.com"
ADMIN_PW0 = "Initial-" + uuid.uuid4().hex
ADMIN_PW = "Changed-" + uuid.uuid4().hex
STATE: dict = {}


def _next_code(totp: pyotp.TOTP) -> str:
    """Wait for a fresh TOTP window so the replay guard accepts the code."""
    time.sleep(30.5 - time.time() % 30)
    return totp.now()


def _bootstrap(email=ADMIN_EMAIL, pw=ADMIN_PW0):
    env = dict(os.environ, BOOTSTRAP_ADMIN_EMAIL=email, BOOTSTRAP_ADMIN_PASSWORD=pw)
    return subprocess.run([sys.executable, "-m", "app.bootstrap"], cwd=SERVICE, env=env,
                          capture_output=True, text=True)


def test_bootstrap_creates_admin_once():
    r1 = _bootstrap()
    assert r1.returncode == 0, r1.stderr
    r2 = _bootstrap()
    assert r2.returncode == 0
    assert "already" in (r2.stdout + r2.stderr).lower()


def test_health(client):
    assert client.get("/health").status_code == 200


def test_metrics_exposed(client):
    r = client.get("/metrics")
    assert r.status_code == 200 and "http_requests_total" in r.text


def test_login_wrong_password(client):
    r = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-123"})
    assert r.status_code == 401


def test_login_unknown_user(client):
    r = client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "wrong-password-123"})
    assert r.status_code == 401


def test_onboarding_flow(client):
    r = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL.upper(), "password": ADMIN_PW0})
    assert r.status_code == 200, r.text
    ot = r.json()["onboarding_token"]
    assert "access_token" not in r.json()
    r = client.post("/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": "short"})
    assert r.status_code in (400, 422)
    r = client.post("/api/v1/auth/onboarding/set-password", json={"onboarding_token": "garbage", "new_password": ADMIN_PW})
    assert r.status_code == 401
    r = client.post("/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": ADMIN_PW})
    assert r.status_code == 200, r.text
    ot = r.json().get("onboarding_token", ot)
    r = client.post("/api/v1/auth/onboarding/mfa-verify", json={"onboarding_token": ot, "totp_code": "123456"})
    assert r.status_code in (400, 422)  # setup not initiated yet
    r = client.post("/api/v1/auth/onboarding/mfa-setup", json={"onboarding_token": ot})
    assert r.status_code == 200
    totp = pyotp.TOTP(r.json()["secret"])
    STATE["totp"] = totp
    r = client.post("/api/v1/auth/onboarding/mfa-verify", json={"onboarding_token": ot, "totp_code": "000000"})
    assert r.status_code == 401
    r = client.post("/api/v1/auth/onboarding/mfa-verify", json={"onboarding_token": ot, "totp_code": totp.now()})
    assert r.status_code == 200, r.text
    assert r.json()["access_token"]


def _login(client):
    r = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PW})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "temp_token" in body and "access_token" not in body
    code = _next_code(STATE["totp"])
    r = client.post("/api/v1/auth/mfa", json={"temp_token": body["temp_token"], "totp_code": code})
    assert r.status_code == 200, r.text
    # The same code cannot be replayed with a new temp token.
    r2 = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PW})
    r3 = client.post("/api/v1/auth/mfa", json={"temp_token": r2.json()["temp_token"], "totp_code": code})
    assert r3.status_code == 401
    return r.json()


def test_login_with_mfa_and_me(client):
    tokens = _login(client)
    STATE["tokens"] = {**tokens, "refresh_token": tokens.get("refresh_token") or client.cookies.get("baseline_rt")}
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    r = client.get("/api/v1/auth/me", headers=h)
    assert r.status_code == 200 and r.json()["email"] == ADMIN_EMAIL


def test_access_token_lifetime_30_minutes():
    from jose import jwt
    claims = jwt.get_unverified_claims(STATE["tokens"]["access_token"])
    assert 0 < claims["exp"] - time.time() <= 30 * 60 + 60


def test_mfa_temp_token_not_accepted_as_access(client):
    r = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PW})
    h = {"Authorization": f"Bearer {r.json()['temp_token']}"}
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401


def test_unauthenticated_me(client):
    assert client.get("/api/v1/auth/me").status_code in (401, 403)
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_user_management(client):
    h = {"Authorization": f"Bearer {STATE['tokens']['access_token']}"}
    r = client.get("/api/v1/users/roles", headers=h)
    assert r.status_code == 200
    r = client.post("/api/v1/users/", headers=h, json={"email": "op@example.com", "password": "short", "role": "OPERATOR"})
    assert r.status_code == 422
    cid = str(uuid.uuid4())
    r = client.post("/api/v1/users/", headers=h, json={
        "email": "op@example.com", "password": "Operator-" + uuid.uuid4().hex,
        "full_name": "Op", "role": "OPERATOR", "client_id": cid})
    assert r.status_code in (200, 201), r.text
    uid = r.json()["id"]
    STATE["op_id"] = uid
    r = client.post("/api/v1/users/", headers=h, json={
        "email": "OP@example.com", "password": "Operator-" + uuid.uuid4().hex, "role": "OPERATOR", "client_id": cid})
    assert r.status_code in (400, 409, 422)
    assert client.get(f"/api/v1/users/{uid}", headers=h).status_code == 200
    assert client.get(f"/api/v1/users/{uid}/permissions", headers=h).status_code == 200
    r = client.get("/api/v1/users/", headers=h)
    assert r.status_code == 200 and r.json()["total"] >= 2
    r = client.put(f"/api/v1/users/{uid}", headers=h, json={"full_name": "Operator One"})
    assert r.status_code == 200 and r.json()["full_name"] == "Operator One"
    r = client.post(f"/api/v1/users/{uid}/reset-password", headers=h, json={"new_password": "Reset-" + uuid.uuid4().hex})
    assert r.status_code in (200, 204, 422)
    assert client.get(f"/api/v1/users/{uuid.uuid4()}", headers=h).status_code == 404


def test_audit_log_readable(client):
    h = {"Authorization": f"Bearer {STATE['tokens']['access_token']}"}
    r = client.get("/api/v1/audit/", headers=h)
    assert r.status_code == 200


def test_audit_event_requires_user_token(client):
    body = {"action": "CREATE", "resource_type": "test"}
    assert client.post("/api/v1/audit/events", json=body).status_code in (401, 403)
    h = {"Authorization": f"Bearer {STATE['tokens']['access_token']}"}
    assert client.post("/api/v1/audit/events", json=body, headers=h).status_code == 201
    r = client.get("/api/v1/audit/", headers=h, params={"action": "create"})
    assert r.status_code == 200


def test_internal_route_requires_token(client, settings):
    p = "/api/v1/internal/users/notification-candidates"
    assert client.get(p).status_code == 401
    assert client.get(p, headers={"X-Internal-Token": "wrong"}).status_code == 401
    r = client.get(p, headers={"X-Internal-Token": settings.internal_service_token})
    assert r.status_code == 200


def test_refresh_rotation_and_logout(client):
    rt = STATE["tokens"]["refresh_token"]
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": rt})
    assert r.status_code == 200
    new = {**r.json(), "refresh_token": client.cookies.get("baseline_rt")}
    assert new["refresh_token"] and new["refresh_token"] != rt
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": new["access_token"]}).status_code == 401
    h = {"Authorization": f"Bearer {new['access_token']}"}
    r = client.post("/api/v1/auth/logout", headers=h, json={"refresh_token": new["refresh_token"]})
    assert r.status_code in (200, 204)
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 401


def test_change_password_and_mfa_disable(client):
    tokens = _login(client)
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    r = client.put("/api/v1/auth/change-password", headers=h,
                   json={"old_password": "wrong-old-password", "new_password": "Another-" + uuid.uuid4().hex})
    assert r.status_code in (400, 422)
    r = client.post("/api/v1/auth/mfa/disable", headers=h, json={"password": ADMIN_PW, "totp_code": "000000"})
    assert r.status_code == 422
    r = client.post("/api/v1/auth/mfa/disable", headers=h, json={"password": "bad-password-xx", "totp_code": STATE["totp"].now()})
    assert r.status_code == 422
    STATE["tokens"] = {**tokens, "refresh_token": tokens.get("refresh_token") or client.cookies.get("baseline_rt")}


def test_sso_login_sets_state_and_pkce(client):
    r = client.get("/api/v1/auth/microsoft/login", follow_redirects=False)
    assert r.status_code in (302, 307)
    loc = r.headers["location"]
    assert "state=" in loc and "code_challenge=" in loc and "nonce=" in loc
    assert "baseline_sso_state" in r.headers.get("set-cookie", "")


def test_sso_callback_rejects_bad_state(client):
    r = client.get("/api/v1/auth/microsoft/callback", params={"code": "x", "state": "forged"}, follow_redirects=False)
    assert r.status_code in (302, 307, 400, 401)
    if r.status_code in (302, 307):
        assert "sso-callback?code=" not in r.headers["location"]


def test_sso_exchange_rejects_unknown_code(client):
    r = client.post("/api/v1/auth/sso/exchange", json={"code": "x" * 32})
    assert r.status_code in (400, 401)


def test_login_throttle(client):
    email = "throttle@example.com"
    codes = [client.post("/api/v1/auth/login", json={"email": email, "password": "bad-password-123"}).status_code
             for _ in range(7)]
    assert 429 in codes


def _onboard(client, email, password):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    ot = body["onboarding_token"]
    new_pw = "Own-" + uuid.uuid4().hex
    r = client.post("/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": new_pw})
    assert r.status_code == 200, r.text
    ot = r.json().get("onboarding_token", ot)
    secret = client.post("/api/v1/auth/onboarding/mfa-setup", json={"onboarding_token": ot}).json()["secret"]
    r = client.post("/api/v1/auth/onboarding/mfa-verify",
                    json={"onboarding_token": ot, "totp_code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_client_admin_is_tenant_scoped(client):
    admin = {"Authorization": f"Bearer {STATE['tokens']['access_token']}"}
    client_a, client_b = str(uuid.uuid4()), str(uuid.uuid4())
    pw = "ClientAdm-" + uuid.uuid4().hex
    r = client.post("/api/v1/users/", headers=admin, json={
        "email": "ca@example.com", "password": pw, "role": "CLIENT_ADMIN", "client_id": client_a})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/users/", headers=admin, json={
        "email": "other@example.com", "password": pw, "role": "READ_ONLY", "client_id": client_b})
    other_id = r.json()["id"]
    ca = _onboard(client, "ca@example.com", pw)
    r = client.get("/api/v1/users/", headers=ca)
    assert r.status_code == 200
    assert all(u.get("client_id") in (client_a, None) for u in r.json()["items"])
    assert all(u["email"] != "other@example.com" for u in r.json()["items"])
    assert client.get(f"/api/v1/users/{other_id}", headers=ca).status_code in (403, 404)
    r = client.post("/api/v1/users/", headers=ca, json={
        "email": "pa2@example.com", "password": pw, "role": "PLATFORM_ADMIN"})
    assert r.status_code == 403
    r = client.post("/api/v1/users/", headers=ca, json={
        "email": "ro@example.com", "password": pw, "role": "READ_ONLY", "client_id": client_b})
    assert r.status_code in (201, 403)
    if r.status_code == 201:  # forced into the admin's own tenant
        assert r.json()["client_id"] == client_a
    r = client.post("/api/v1/users/", headers=ca, json={
        "email": "ro2@example.com", "password": pw, "role": "READ_ONLY", "client_id": client_a})
    assert r.status_code == 201
    ro = _onboard(client, "ro2@example.com", pw)
    r = client.get("/api/v1/users/", headers=ro)
    assert r.status_code in (200, 403)
    if r.status_code == 200:
        assert all(u.get("client_id") == client_a for u in r.json()["items"])
    assert client.post("/api/v1/users/", headers=ro, json={
        "email": "x@example.com", "password": pw, "role": "READ_ONLY"}).status_code == 403
    assert client.get("/api/v1/audit/", headers=ro).status_code in (200, 403)
    STATE["ro_pw"] = pw


def test_deactivated_user_cannot_login(client):
    admin = {"Authorization": f"Bearer {STATE['tokens']['access_token']}"}
    pw = "Gone-" + uuid.uuid4().hex
    r = client.post("/api/v1/users/", headers=admin, json={
        "email": "gone@example.com", "password": pw, "role": "READ_ONLY", "client_id": str(uuid.uuid4())})
    uid = r.json()["id"]
    assert client.delete(f"/api/v1/users/{uid}", headers=admin).status_code in (200, 204)
    r = client.post("/api/v1/auth/login", json={"email": "gone@example.com", "password": pw})
    assert r.status_code in (401, 403)


def test_users_of_a_deactivated_client_are_locked_out(client):
    """Client data retention: no sign-in or API access while the client is deactivated."""
    import redis as redis_sync

    from services.shared import client_retention, testing

    # auth-service tests run without core-service's tables; add the client
    # table and the owner function core's migrate creates.
    testing.owner_sql("CREATE TABLE IF NOT EXISTS clients (id uuid PRIMARY KEY, name varchar(255) NOT NULL,"
                      " is_active boolean NOT NULL DEFAULT true, created_at timestamptz, updated_at timestamptz)")
    testing.owner_sql(client_retention.CLIENT_ACTIVE_FUNCTION)
    for grant in client_retention.CLIENT_ACTIVE_FUNCTION_GRANTS:
        testing.owner_sql(grant)
    admin = {"Authorization": f"Bearer {STATE['tokens']['access_token']}"}
    cid = str(uuid.uuid4())
    testing.owner_sql("INSERT INTO clients (id, name, is_active) VALUES ($1, 'Paused', true)", uuid.UUID(cid))
    pw = "Paused-" + uuid.uuid4().hex
    r = client.post("/api/v1/users/", headers=admin, json={
        "email": "paused@example.com", "password": pw, "role": "READ_ONLY", "client_id": cid})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/auth/login", json={"email": "paused@example.com", "password": pw})
    ot = r.json()["onboarding_token"]
    pw = "Own-" + uuid.uuid4().hex
    r = client.post("/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": pw})
    ot = r.json().get("onboarding_token", ot)
    secret = client.post("/api/v1/auth/onboarding/mfa-setup", json={"onboarding_token": ot}).json()["secret"]
    r = client.post("/api/v1/auth/onboarding/mfa-verify",
                    json={"onboarding_token": ot, "totp_code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200, r.text
    session = {"Authorization": f"Bearer {r.json()['access_token']}"}
    refresh = r.json()["refresh_token"]
    assert client.get("/api/v1/auth/me", headers=session).status_code == 200

    # Deactivate the way core-service does: the database row and the Redis block.
    testing.owner_sql("UPDATE clients SET is_active = false WHERE id = $1", uuid.UUID(cid))
    r = redis_sync.from_url(os.environ["TEST_REDIS_URL"])
    r.set(client_retention.deactivated_key(cid), "1")
    assert client.get("/api/v1/auth/me", headers=session).status_code == 401
    login = client.post("/api/v1/auth/login", json={"email": "paused@example.com", "password": pw})
    assert login.status_code == 401 and "deactivated" in login.text
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert refreshed.status_code in (401, 403)

    # Restored: the user can sign in again.
    testing.owner_sql("UPDATE clients SET is_active = true WHERE id = $1", uuid.UUID(cid))
    r.delete(client_retention.deactivated_key(cid))
    login = client.post("/api/v1/auth/login", json={"email": "paused@example.com", "password": pw})
    assert login.status_code == 200, login.text


def test_role_update_and_listing_filters(client):
    admin = {"Authorization": f"Bearer {STATE['tokens']['access_token']}"}
    uid = STATE["op_id"]
    r = client.put(f"/api/v1/users/{uid}", headers=admin, json={"role": "AUDITOR"})
    assert r.status_code == 200 and r.json()["role"] == "AUDITOR"
    r = client.get("/api/v1/users/", headers=admin, params={"role": "AUDITOR", "search": "op@", "page": 1, "page_size": 5})
    assert r.status_code == 200
    r = client.get("/api/v1/users/", headers=admin, params={"is_active": "true"})
    assert r.status_code == 200


def test_password_reset_with_enrolled_mfa_still_requires_mfa(client):
    """Regression: set-password after an admin reset must not skip MFA."""
    admin = {"Authorization": f"Bearer {STATE['tokens']['access_token']}"}
    pw = "Enrolled-" + uuid.uuid4().hex
    r = client.post("/api/v1/users/", headers=admin, json={
        "email": "mfauser@example.com", "password": pw, "role": "READ_ONLY", "client_id": str(uuid.uuid4())})
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    r = client.post("/api/v1/auth/login", json={"email": "mfauser@example.com", "password": pw})
    body = r.json()
    assert body["password_policy"]["min_length"] >= 8
    ot = body["onboarding_token"]
    pw = "Own-" + uuid.uuid4().hex
    client.post("/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": pw})
    secret = client.post("/api/v1/auth/onboarding/mfa-setup", json={"onboarding_token": ot}).json()["secret"]
    totp = pyotp.TOTP(secret)
    r = client.post("/api/v1/auth/onboarding/mfa-verify", json={"onboarding_token": ot, "totp_code": totp.now()})
    assert r.status_code == 200, r.text

    # Admin resets the password: the user is enrolled in MFA.
    r = client.post(f"/api/v1/users/{uid}/reset-password", headers=admin, json={})
    assert r.status_code == 200, r.text
    temp = r.json()["temporary_password"]
    r = client.post("/api/v1/auth/login", json={"email": "mfauser@example.com", "password": temp})
    body = r.json()
    assert body["onboarding_required"] and body["next_step"] == "set_password"
    ot = body["onboarding_token"]
    # The onboarding token cannot re-enrol MFA over the existing secret.
    assert client.post("/api/v1/auth/onboarding/mfa-setup", json={"onboarding_token": ot}).status_code == 401
    assert client.post("/api/v1/auth/onboarding/mfa-verify",
                       json={"onboarding_token": ot, "totp_code": totp.now()}).status_code == 401
    r = client.post("/api/v1/auth/onboarding/set-password",
                    json={"onboarding_token": ot, "new_password": "Fresh-" + uuid.uuid4().hex})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "access_token" not in body and "refresh_token" not in body
    assert body["mfa_required"] is True and body["temp_token"]
    assert "baseline_rt" not in r.headers.get("set-cookie", "")
    # The temp token is not a session.
    h = {"Authorization": f"Bearer {body['temp_token']}"}
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    r = client.post("/api/v1/auth/mfa", json={"temp_token": body["temp_token"], "totp_code": _next_code(totp)})
    assert r.status_code == 200, r.text
    assert r.json()["access_token"]
