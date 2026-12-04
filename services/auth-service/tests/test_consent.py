"""Consent: purposes, record, withdraw, admin rules, history, audit, RLS, export, enforcement feed."""
import uuid

import pytest

from services.shared import testing


@pytest.fixture(scope="module")
def people(client):
    cid = uuid.uuid4()
    testing.owner_sql("INSERT INTO clients (id,name,is_active,created_at,updated_at) VALUES ($1,'C',true,now(),now())", cid) \
        if testing.owner_sql("SELECT to_regclass('public.clients')", fetch=True)[0][0] else None
    ids = {}
    for role in ("CLIENT_ADMIN", "OPERATOR"):
        uid = uuid.uuid4()
        testing.owner_sql(
            "INSERT INTO users (id,email,hashed_password,role,client_id,is_active,mfa_enabled,created_at,updated_at)"
            " VALUES ($1,$2,'x',$3,$4,true,false,now(),now())", uid, f"{role.lower()}-{uid.hex[:6]}@example.com", role, cid)
        ids[role] = (str(uid), testing.token(role, str(cid), sub=str(uid)))
    return str(cid), ids


def test_purposes_public_list(client, people):
    _, ids = people
    r = client.get("/api/v1/consents/purposes", headers=ids["OPERATOR"][1])
    keys = {p["purpose"]: p for p in r.json()["items"]}
    assert keys["marketing_email"]["default"] is False and keys["alert_email"]["basis"] == "legitimate_interest"


def test_record_withdraw_history_and_audit(client, people):
    _, ids = people
    uid, h = ids["OPERATOR"]
    st = {i["purpose"]: i for i in client.get("/api/v1/users/me/consents", headers=h).json()["items"]}
    assert st["marketing_email"]["granted"] is False and st["alert_email"]["granted"] is True
    assert st["alert_email"]["explicit"] is False
    r = client.post("/api/v1/users/me/consents", headers=h, json={"purpose": "marketing_email", "granted": True})
    assert r.status_code == 201 and r.json()["policy_version"]
    assert client.post("/api/v1/users/me/consents", headers=h, json={"purpose": "nope", "granted": True}).status_code == 422
    assert client.delete("/api/v1/users/me/consents/alert_email", headers=h).status_code == 200
    body = client.get("/api/v1/users/me/consents", headers=h).json()
    st = {i["purpose"]: i for i in body["items"]}
    assert st["marketing_email"]["granted"] is True and st["alert_email"]["granted"] is False
    assert len(body["history"]) == 2
    client.delete("/api/v1/users/me/consents/marketing_email", headers=h)
    st = {i["purpose"]: i["granted"] for i in client.get("/api/v1/users/me/consents", headers=h).json()["items"]}
    assert st["marketing_email"] is False
    rows = testing.owner_sql("SELECT count(*) FROM audit_logs WHERE resource_type='consent' AND resource_id=$1", uid, fetch=True)
    assert rows[0][0] == 3


def test_admin_can_record_withdrawal_but_not_grant(client, people):
    cid, ids = people
    uid, _ = ids["OPERATOR"]
    ah = ids["CLIENT_ADMIN"][1]
    assert client.post(f"/api/v1/users/{uid}/consents", headers=ah,
                       json={"purpose": "product_analytics", "granted": True}).status_code == 403
    r = client.post(f"/api/v1/users/{uid}/consents", headers=ah, json={"purpose": "alert_sms", "granted": False})
    assert r.status_code == 201 and r.json()["source"] == "admin"
    assert client.get(f"/api/v1/users/{uid}/consents", headers=ah).status_code == 200
    other = testing.token("CLIENT_ADMIN", str(uuid.uuid4()))
    assert client.get(f"/api/v1/users/{uid}/consents", headers=other).status_code in (401, 403, 404)
    assert client.get(f"/api/v1/users/{uuid.uuid4()}/consents", headers=ah).status_code == 404
    assert client.get(f"/api/v1/users/{uid}/consents", headers=ids["OPERATOR"][1]).status_code == 403


def test_enforcement_feed_and_export(client, people):
    cid, ids = people
    uid, h = ids["OPERATOR"]
    r = client.get("/api/v1/internal/users/notification-candidates", headers=testing.internal(),
                   params={"client_id": cid})
    me = [u for u in r.json()["items"] if u["id"] == uid][0]
    assert me["consents"]["alert_email"] is False and me["consents"]["alert_sms"] is False
    exp = client.get("/api/v1/users/me/data-export", headers=h).json()
    assert exp["consents"]["current"]["alert_email"] is False and exp["consents"]["history"]


def test_consents_isolated_by_rls(people):
    import asyncio
    import os

    import asyncpg

    cid, ids = people

    async def go():
        c = await asyncpg.connect(os.environ["DATABASE_URL"].replace("+asyncpg", ""))
        await c.execute("BEGIN")
        await c.execute("SELECT set_config('app.current_client_id', $1, true)", str(uuid.uuid4()))
        n = await c.fetchval("SELECT count(*) FROM user_consents")
        await c.execute("ROLLBACK")
        await c.execute("BEGIN")
        await c.execute("SELECT set_config('app.current_client_id', $1, true)", cid)
        m = await c.fetchval("SELECT count(*) FROM user_consents")
        await c.close()
        return n, m
    n, m = asyncio.run(go())
    assert n == 0 and m >= 4
