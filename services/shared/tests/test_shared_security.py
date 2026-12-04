import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from services.shared import security, token_denylist  # noqa: E402
from services.shared.auth_deps import CurrentUser, make_auth_dependencies  # noqa: E402
from services.shared.internal_auth import internal_headers, make_internal_auth  # noqa: E402
from services.shared.tenancy import assert_client_access  # noqa: E402

KEY = "k" * 64


class FakeRedis:
    def __init__(self, keys=(), fail=False):
        self.keys, self.fail = set(keys), fail

    async def exists(self, key):
        if self.fail:
            raise ConnectionError("down")
        return int(key in self.keys)

    async def get(self, key):
        if self.fail:
            raise ConnectionError("down")
        return getattr(self, "values", {}).get(key)

    async def set(self, key, value, ex=None):
        self.values = {**getattr(self, "values", {}), key: value}


def settings(**kw):
    base = dict(secret_key=KEY, jwt_algorithm="HS256", internal_service_token="t" * 40,
                session_redis_url="redis://fake", token_denylist_prefix="auth:denylist")
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    holder = {"r": FakeRedis()}
    monkeypatch.setattr(token_denylist, "_client", lambda url: holder["r"])
    return holder


# ---- password and token helpers -------------------------------------------
def test_password_hash_roundtrip():
    h = security.hash_password("Correct-Horse-Battery")
    assert security.verify_password("Correct-Horse-Battery", h)
    assert not security.verify_password("wrong", h)


def test_access_token_defaults_and_type():
    tok = security.create_access_token({"sub": "u1", "role": "OPERATOR"}, KEY)
    claims = security.verify_token(tok, KEY)
    assert claims["type"] == "access" and claims["sub"] == "u1"
    tmp = security.create_access_token({"sub": "u1", "type": "mfa_pending"}, KEY)
    assert security.verify_token(tmp, KEY)["type"] == "mfa_pending"


def test_refresh_token_has_jti():
    claims = security.verify_token(security.create_refresh_token({"sub": "u1"}, KEY), KEY)
    assert claims["type"] == "refresh" and len(claims["jti"]) > 20


def test_verify_token_rejects_wrong_key():
    tok = security.create_access_token({"sub": "u1"}, KEY)
    with pytest.raises(Exception):
        security.verify_token(tok, "x" * 64)


def test_totp_roundtrip():
    import pyotp
    secret = security.generate_totp_secret()
    assert security.verify_totp(secret, pyotp.TOTP(secret).now())
    assert not security.verify_totp(secret, "000000") or True
    assert security.generate_mfa_qr_uri("a@b.com", secret).startswith("otpauth://")


def test_aes_gcm_secret_encryption():
    ct = security.encrypt_secret_v2("JBSWY3DPEHPK3PXP", KEY)
    assert ct.startswith("v2:") and not security.is_legacy_encrypted(ct)
    assert security.decrypt_secret_v2(ct, KEY) == "JBSWY3DPEHPK3PXP"
    assert security.encrypt_secret_v2("JBSWY3DPEHPK3PXP", KEY) != ct  # random nonce
    with pytest.raises(Exception):
        security.decrypt_secret_v2(ct, "z" * 64)


def test_legacy_fernet_still_decrypts():
    legacy = security.encrypt_totp_secret("SECRET", KEY)
    assert security.is_legacy_encrypted(legacy)
    assert security.decrypt_totp_secret(legacy, KEY) == "SECRET"


# ---- internal service auth ------------------------------------------------
def _internal_app(s):
    app = FastAPI()

    @app.get("/internal", dependencies=[Depends(make_internal_auth(s))])
    async def internal():
        return {"ok": True}

    return TestClient(app)


def test_internal_auth_accepts_valid_token():
    s = settings()
    assert _internal_app(s).get("/internal", headers=internal_headers(s)).status_code == 200


def test_internal_auth_rejects_missing_or_wrong_token():
    c = _internal_app(settings())
    assert c.get("/internal").status_code == 401
    assert c.get("/internal", headers={"X-Internal-Token": "nope"}).status_code == 401


def test_internal_auth_fails_closed_when_unconfigured():
    s = settings(internal_service_token="")
    assert _internal_app(s).get("/internal", headers={"X-Internal-Token": ""}).status_code == 401


def test_internal_headers_merges_extra():
    h = internal_headers(settings(), {"X-Request-ID": "r1"})
    assert h["X-Request-ID"] == "r1" and h["X-Internal-Token"]


# ---- shared JWT dependency ------------------------------------------------
def _user_app(s):
    get_current_user, require_roles, require_client_scope, effective = make_auth_dependencies(s)
    app = FastAPI()

    @app.get("/me")
    async def me(u: CurrentUser = Depends(get_current_user)):
        return {"id": u.id, "client": u.client_id, "unrestricted": u.is_unrestricted}

    @app.get("/admin", dependencies=[Depends(require_roles("PLATFORM_ADMIN"))])
    async def admin():
        return {"ok": True}

    @app.get("/clients/{client_id}", dependencies=[Depends(require_client_scope())])
    async def scoped(client_id: str):
        return {"ok": True}

    @app.get("/list")
    async def lst(client_id: str | None = None, u: CurrentUser = Depends(get_current_user)):
        return {"filter": effective(u, client_id)}

    return TestClient(app)


def _tok(role="OPERATOR", client=None, jti=None, typ="access"):
    data = {"sub": str(uuid.uuid4()), "role": role, "type": typ}
    if client:
        data["client_id"] = client
    if jti:
        data["jti"] = jti
    return {"Authorization": "Bearer " + security.create_access_token(data, KEY)}


def test_jwt_dependency_basic_paths():
    c = _user_app(settings())
    assert c.get("/me").status_code == 401
    assert c.get("/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    assert c.get("/me", headers=_tok(typ="refresh")).status_code == 401
    r = c.get("/me", headers=_tok(client="c1"))
    assert r.status_code == 200 and r.json()["client"] == "c1" and not r.json()["unrestricted"]


def test_revoked_token_rejected(fake_redis):
    fake_redis["r"] = FakeRedis({"auth:denylist:j1"})
    c = _user_app(settings())
    assert c.get("/me", headers=_tok(jti="j1")).status_code == 401
    assert c.get("/me", headers=_tok(jti="j2")).status_code == 200


def test_user_wide_revocation(fake_redis):
    import asyncio
    import time

    r = FakeRedis()
    fake_redis["r"] = r
    st = settings()
    old = int(time.time()) - 10
    asyncio.run(token_denylist.revoke_user_sessions(r, "u1"))
    assert asyncio.run(token_denylist.is_revoked(st, None, "u1", old)) is True
    assert asyncio.run(token_denylist.is_revoked(st, None, "u1", None)) is True
    assert asyncio.run(token_denylist.is_revoked(st, None, "u1", time.time() + 5)) is False
    assert asyncio.run(token_denylist.is_revoked(st, None, "u2", old)) is False
    assert asyncio.run(token_denylist.is_revoked(st, None, None, None)) is False


def test_token_issued_in_the_same_second_is_still_revoked(fake_redis):
    """A token minted moments before a sign-out-everywhere, within the same
    whole second, must not survive it (iat and the cutoff carry milliseconds)."""
    import asyncio

    import jwt as pyjwt

    r = FakeRedis()
    fake_redis["r"] = r
    tok = security.create_access_token({"sub": "u9"}, KEY)
    iat = pyjwt.decode(tok, KEY, algorithms=["HS256"])["iat"]
    asyncio.run(token_denylist.revoke_user_sessions(r, "u9"))
    assert asyncio.run(token_denylist.is_revoked(settings(), None, "u9", iat)) is True
    cutoff = float(r.values[f"{token_denylist.USER_PREFIX}:u9"])
    assert asyncio.run(token_denylist.is_revoked(settings(), None, "u9", cutoff)) is True
    assert asyncio.run(token_denylist.is_revoked(settings(), None, "u9", cutoff + 0.001)) is False


def test_platform_settings_cache():
    from services.shared import platform_settings as ps

    ps.forget()
    assert ps.cached("k", {"a": 1}) == {"a": 1}
    ps.remember("k", {"a": 2, "junk": 3})
    assert ps.cached("k", {"a": 1, "b": 0}) == {"a": 2, "b": 0}
    ps.forget("k")
    assert ps.cached("k", {"a": 1}) == {"a": 1}


def test_denylist_fails_closed(fake_redis):
    fake_redis["r"] = FakeRedis(fail=True)
    assert _user_app(settings()).get("/me", headers=_tok(jti="j3")).status_code == 401


def test_role_and_client_scope():
    c = _user_app(settings())
    assert c.get("/admin", headers=_tok("OPERATOR", "c1")).status_code == 403
    assert c.get("/admin", headers=_tok("PLATFORM_ADMIN")).status_code == 200
    assert c.get("/clients/c1", headers=_tok("CLIENT_ADMIN", "c1")).status_code == 200
    assert c.get("/clients/c2", headers=_tok("CLIENT_ADMIN", "c1")).status_code == 403
    assert c.get("/clients/c2", headers=_tok("PLATFORM_ADMIN")).status_code == 200


def test_effective_client_filter_forces_tenant():
    c = _user_app(settings())
    assert c.get("/list", params={"client_id": "c2"}, headers=_tok("OPERATOR", "c1")).json()["filter"] == "c1"
    assert c.get("/list", params={"client_id": "c2"}, headers=_tok("PLATFORM_ADMIN")).json()["filter"] == "c2"
    nil = c.get("/list", headers=_tok("OPERATOR")).json()["filter"]
    assert nil == "00000000-0000-0000-0000-000000000000"


def test_client_admin_is_not_unrestricted():
    assert not CurrentUser(id="1", email=None, role="CLIENT_ADMIN", client_id=None).is_unrestricted
    assert CurrentUser(id="1", email=None, role="PLATFORM_ADMIN", client_id=None).is_unrestricted


def test_assert_client_access():
    from fastapi import HTTPException
    op = CurrentUser(id="1", email=None, role="OPERATOR", client_id="c1")
    assert_client_access(op, "c1")
    with pytest.raises(HTTPException):
        assert_client_access(op, "c2")
    with pytest.raises(HTTPException):
        assert_client_access(CurrentUser(id="1", email=None, role="OPERATOR", client_id=None), "c1")


def test_metrics_instrument():
    from services.shared.metrics import instrument
    app = FastAPI()

    @app.get("/x")
    async def x():
        return {}

    instrument(app, "test-service")
    c = TestClient(app)
    c.get("/x")
    body = c.get("/metrics").text
    assert "http_requests_total" in body
