"""GDPR: export, erasure (anonymisation) and retention."""
import uuid

from services.shared import testing
from tests.test_users_more import PW, make_user


def test_export_and_erase(client):
    a, b = uuid.uuid4(), uuid.uuid4()
    _, _, pa = make_user("PLATFORM_ADMIN")
    ca_id, _, ca = make_user("CLIENT_ADMIN", a)
    _, _, cb = make_user("CLIENT_ADMIN", b)
    uid, email, h = make_user("OPERATOR", a)
    testing.owner_sql("INSERT INTO audit_logs (user_id,user_email,action,ip_address,user_agent,tenant_id,created_at)"
                      " VALUES ($1,$2,'LOGIN','203.0.113.9','UA',$3,now())", uid, email, a)
    me = client.get("/api/v1/users/me/data-export", headers=h)
    assert me.status_code == 200, me.text
    d = me.json()
    assert d["subject"]["email"] == email and d["subject"]["role"] == "OPERATOR"
    assert any(x["ip_address"] == "203.0.113.9" for x in d["audit_trail"])
    assert client.get(f"/api/v1/users/{uid}/data-export", headers=ca).status_code == 200
    assert client.get(f"/api/v1/users/{uid}/data-export", headers=cb).status_code in (403, 404)
    assert client.get(f"/api/v1/users/{uid}/data-export", headers=h).status_code == 403
    assert client.get(f"/api/v1/users/{uuid.uuid4()}/data-export", headers=pa).status_code == 404

    assert client.post(f"/api/v1/users/{ca_id}/erase", headers=ca).status_code in (400, 422)
    pa2, _, _ = make_user("PLATFORM_ADMIN")
    assert client.post(f"/api/v1/users/{pa2}/erase", headers=ca).status_code in (403, 404)
    assert client.post(f"/api/v1/users/{uid}/erase", headers=cb).status_code in (403, 404)
    r = client.post(f"/api/v1/users/{uid}/erase", headers=ca)
    assert r.status_code == 200 and r.json()["erased"] is True
    row = testing.owner_sql("SELECT email, full_name, is_active, mfa_secret_encrypted FROM users WHERE id=$1",
                            uid, fetch=True)[0]
    assert row["email"].endswith("@erased.invalid") and row["full_name"] is None and row["is_active"] is False
    logs = testing.owner_sql("SELECT user_email, ip_address FROM audit_logs WHERE user_id=$1 AND action='LOGIN'",
                             uid, fetch=True)
    assert logs and all(x["user_email"] is None and x["ip_address"] is None for x in logs)
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PW}).status_code == 401


def test_retention(client, monkeypatch):
    _, _, pa = make_user("PLATFORM_ADMIN")
    old_id, old_email, _ = make_user("READ_ONLY", uuid.uuid4(), active=False)
    testing.owner_sql("UPDATE users SET updated_at = now() - interval '400 days' WHERE id=$1", old_id)
    testing.owner_sql("INSERT INTO audit_logs (user_email,action,created_at) VALUES ('x@example.com','VIEW', now() - interval '800 days')")
    r = client.put("/api/v1/auth/retention-policy", headers=pa, json={
        "audit_days": 730, "erase_deactivated_after_days": 365, "health_days": 395, "reports_days": 730})
    assert r.status_code == 200, r.text
    _, _, ca = make_user("CLIENT_ADMIN", uuid.uuid4())
    assert client.post("/api/v1/users/gdpr/retention/run", headers=ca).status_code == 403
    r = client.post("/api/v1/users/gdpr/retention/run", headers=pa)
    assert r.status_code == 200, r.text
    assert r.json()["audit_deleted"] >= 1 and r.json()["users_erased"] >= 1
    assert testing.owner_sql("SELECT email FROM users WHERE id=$1", old_id, fetch=True)[0]["email"].endswith("@erased.invalid")
