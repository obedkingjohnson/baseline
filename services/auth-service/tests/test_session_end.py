"""Session timeout (default 4 hours) and immediate sign-out when an admin
deactivates, erases or deletes a user."""
import time
import uuid
from datetime import timedelta
from unittest import mock

import pytest
from fastapi import Depends
from jose import jwt

from tests.test_users_more import make_user


@pytest.fixture(scope="module")
def other_service(client, settings):
    """A stand-in for core/upload/analytics: trusts the JWT plus the shared
    revocation list, never the users table. Mounted on the test app so it
    shares the event loop (and Redis client) with it."""
    from app.main import app
    from services.shared.auth_deps import make_auth_dependencies

    get_current_user, *_ = make_auth_dependencies(settings)

    async def thing(user=Depends(get_current_user)):
        return {"id": user.id}

    app.add_api_route("/test-only/other-service", thing, methods=["GET"])

    class Other:
        def get(self, _path, headers):
            return client.get("/test-only/other-service", headers=headers)

    return Other()


def test_default_session_timeout_is_four_hours():
    from app.services import policy

    assert policy.SessionPolicy().timeout_minutes == 240
    assert policy.DEFAULT_SESSION_TIMEOUT_MINUTES == 240


@pytest.mark.parametrize("action", ["deactivate", "erase", "delete"])
def test_admin_action_ends_live_sessions_everywhere(client, other_service, action):
    tenant = uuid.uuid4()
    _, _, pa = make_user("PLATFORM_ADMIN")
    uid, _, h = make_user("OPERATOR", tenant)
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    assert other_service.get("/thing", headers=h).status_code == 200
    time.sleep(0.01)  # the cutoff is later than the token's issue time
    if action == "deactivate":
        r = client.put(f"/api/v1/users/{uid}", headers=pa, json={"is_active": False})
    elif action == "erase":
        r = client.post(f"/api/v1/users/{uid}/erase", headers=pa)
    else:
        r = client.delete(f"/api/v1/users/{uid}", headers=pa)
    assert r.status_code in (200, 204), r.text
    # The very next request on any service is refused.
    assert other_service.get("/thing", headers=h).status_code == 401
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401


def _refresh_token(settings, sub, issued_ago: timedelta, lifetime=timedelta(days=7)):
    now = time.time()
    iat = now - issued_ago.total_seconds()
    return jwt.encode({"sub": str(sub), "type": "refresh", "jti": uuid.uuid4().hex,
                       "iat": round(iat, 3), "exp": int(iat + lifetime.total_seconds())},
                      settings.secret_key, algorithm="HS256")


def test_refresh_refused_past_session_timeout(client, settings):
    uid, _, h = make_user("OPERATOR", uuid.uuid4())
    with mock.patch("app.services.policy.session_timeout", return_value=timedelta(hours=4)):
        # Issued under an older 7 day timeout, 5 hours ago: over the 4 hour limit.
        old = _refresh_token(settings, uid, timedelta(hours=5))
        r = client.post("/api/v1/auth/refresh", json={"refresh_token": old})
        assert r.status_code == 401 and "timed out" in r.text
        fresh = _refresh_token(settings, uid, timedelta(hours=1))
        r = client.post("/api/v1/auth/refresh", json={"refresh_token": fresh})
        assert r.status_code == 200, r.text
        new_rt = jwt.get_unverified_claims(r.json().get("refresh_token") or client.cookies.get("baseline_rt"))
        assert new_rt["exp"] - new_rt["iat"] <= 4 * 3600 + 1


def test_me_reports_session_timeout(client):
    _, _, h = make_user("OPERATOR", uuid.uuid4())
    with mock.patch("app.services.policy.session_timeout", return_value=timedelta(hours=4)):
        assert client.get("/api/v1/auth/me", headers=h).json()["session_timeout_minutes"] == 240
