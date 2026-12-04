"""Members can be invited by email and accept with their own password."""
import uuid

from tests.test_users_more import make_user


def test_invite_and_accept(client):
    _, _, admin = make_user("PLATFORM_ADMIN")
    created = client.post("/api/v1/users/invites", headers=admin, json={
        "email": "new.operator@example.com", "role": "OPERATOR", "full_name": "New Operator",
    })
    assert created.status_code == 201, created.text
    token = created.json()["token"]
    assert created.json()["emailed"] is False
    listed = client.get("/api/v1/users/invites", headers=admin)
    assert listed.status_code == 200
    assert any(item["email"] == "new.operator@example.com" for item in listed.json()["items"])
    accepted = client.post("/api/v1/auth/invites/accept", json={
        "token": token, "password": "A-long-password-1", "full_name": "New Operator",
    })
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["role"] == "OPERATOR"
    again = client.post("/api/v1/auth/invites/accept", json={"token": token, "password": "A-long-password-1"})
    assert again.status_code == 422


def test_client_admin_cannot_invite_a_platform_admin(client):
    _, _, admin = make_user("CLIENT_ADMIN", uuid.uuid4())
    denied = client.post("/api/v1/users/invites", headers=admin, json={
        "email": "root@example.com", "role": "PLATFORM_ADMIN",
    })
    assert denied.status_code == 422
