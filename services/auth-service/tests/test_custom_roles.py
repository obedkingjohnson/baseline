"""Custom roles (FR-U-005): CRUD, tenancy, assignment and enforcement."""
import uuid


from services.shared import permissions as P
from tests.test_users_more import make_user


def test_permission_matching():
    assert P.valid("alerts:read") and P.valid("*:read") and P.valid("reports:*")
    assert not P.valid("alerts") and not P.valid("nope:read") and not P.valid("alerts:fly")
    perms = ["alerts:read", "reports:*"]
    assert P.allowed(perms, "GET", "/api/v1/alerts/")
    assert not P.allowed(perms, "PUT", "/api/v1/alerts/x/acknowledge")
    assert P.allowed(perms, "DELETE", "/api/v1/reports/1")
    assert not P.allowed(perms, "GET", "/api/v1/clients/")
    assert P.allowed([], "POST", "/api/v1/auth/logout")
    assert P.allowed(["*:read"], "GET", "/api/v1/assets/")
    assert P.allowed([], "GET", "/health")


def test_custom_role_lifecycle(client):
    a, b = uuid.uuid4(), uuid.uuid4()
    _, _, pa = make_user("PLATFORM_ADMIN")
    _, _, ca = make_user("CLIENT_ADMIN", a)
    _, _, cb = make_user("CLIENT_ADMIN", b)
    assert client.get("/api/v1/users/custom-roles/permissions", headers=ca).json()["resources"]
    body = {"name": "Alert watcher", "permissions": ["alerts:read", "users:read", "alerts:read"]}
    assert client.post("/api/v1/users/custom-roles", headers=ca, json={**body, "permissions": ["x:y"]}).status_code == 422
    assert client.post("/api/v1/users/custom-roles", headers=ca, json={**body, "client_id": str(b)}).status_code == 403
    r = client.post("/api/v1/users/custom-roles", headers=ca, json=body)
    assert r.status_code == 201, r.text
    role = r.json()
    assert role["client_id"] == str(a) and role["permissions"] == ["alerts:read", "users:read"]
    assert client.post("/api/v1/users/custom-roles", headers=ca, json=body).status_code in (400, 409, 422)
    shared = client.post("/api/v1/users/custom-roles", headers=pa, json={"name": "Global viewer",
                                                                       "permissions": ["*:read"]}).json()
    names = {x["name"] for x in client.get("/api/v1/users/custom-roles", headers=ca).json()}
    assert {"Alert watcher", "Global viewer"} <= names
    assert "Alert watcher" not in {x["name"] for x in client.get("/api/v1/users/custom-roles", headers=cb).json()}
    assert client.put(f"/api/v1/users/custom-roles/{shared['id']}", headers=ca,
                      json={"name": "x", "permissions": ["*:*"]}).status_code == 403
    assert client.put(f"/api/v1/users/custom-roles/{role['id']}", headers=cb,
                      json={"name": "x", "permissions": ["*:*"]}).status_code in (403, 404)
    r = client.put(f"/api/v1/users/custom-roles/{role['id']}", headers=ca,
                   json={"name": "Alert watcher", "permissions": ["alerts:read", "users:read", "auth:read"][:2]})
    assert r.status_code == 200

    # Assign to an operator in client A; the live role narrows access at once.
    op_id, _, op = make_user("OPERATOR", a)
    other_id, _, _ = make_user("OPERATOR", b)
    assert client.put(f"/api/v1/users/{other_id}/custom-role", headers=ca,
                      json={"custom_role_id": role["id"]}).status_code in (403, 404)
    pa_id, _, _ = make_user("PLATFORM_ADMIN")
    assert client.put(f"/api/v1/users/{pa_id}/custom-role", headers=pa,
                      json={"custom_role_id": shared["id"]}).status_code in (400, 422)
    assert client.put(f"/api/v1/users/{uuid.uuid4()}/custom-role", headers=pa, json={}).status_code == 404
    b_role = client.post("/api/v1/users/custom-roles", headers=cb, json={"name": "B", "permissions": ["*:read"]}).json()
    assert client.put(f"/api/v1/users/{op_id}/custom-role", headers=pa,
                      json={"custom_role_id": b_role["id"]}).status_code in (400, 422)
    r = client.put(f"/api/v1/users/{op_id}/custom-role", headers=ca, json={"custom_role_id": role["id"]})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/users/", headers=op).status_code == 200            # users:read
    assert client.patch(f"/api/v1/users/{op_id}/profile", headers=op, json={"job_title": "x"}).status_code == 403  # users:write not granted
    assert client.get("/api/v1/auth/me", headers=op).status_code == 200          # own session always allowed
    assert client.get(f"/api/v1/users/{op_id}", headers=ca).json()["custom_role_id"] == role["id"]

    # Tokens carry the permission list for the other services.
    from app.models.user import User
    from app.services.auth_service import create_tokens
    from services.shared.security import verify_token
    from app.config import settings

    async def tok():
        from sqlalchemy import select
        from app.database import async_session_factory
        from services.shared import rls
        with rls.system_context():
            async with async_session_factory() as s:
                u = (await s.execute(select(User).where(User.id == op_id))).scalar_one()
                return create_tokens(u, settings.secret_key)["access_token"]
    payload = verify_token(client.portal.call(tok), settings.secret_key)
    assert payload["perms"] == ["alerts:read", "users:read"]

    assert client.delete(f"/api/v1/users/custom-roles/{role['id']}", headers=cb).status_code in (403, 404)
    assert client.delete(f"/api/v1/users/custom-roles/{role['id']}", headers=ca).status_code == 204
    assert client.patch(f"/api/v1/users/{op_id}/profile", headers=op, json={"job_title": "y"}).status_code == 200  # role removed, ceiling applies
    assert client.delete(f"/api/v1/users/custom-roles/{role['id']}", headers=ca).status_code == 404
    assert client.put(f"/api/v1/users/{op_id}/custom-role", headers=ca, json={"custom_role_id": None}).status_code == 200
