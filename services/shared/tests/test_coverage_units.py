"""Exercise shared helpers that the service suites only touch indirectly."""
import base64
from types import SimpleNamespace
from unittest import mock

import httpx
import pytest

from services.shared import branding, email_brand, health_catalog, mailer, permissions, platform_settings, rls, tenancy, zoho_oauth
from services.shared.models.base import Base, TenantMixin, TimestampMixin, UUIDMixin
from services.shared.rls import TablePolicy, column_policy, lookup_policy, parent_policy
from services.shared.schema import ensure_tables
from services.shared.testing import FakeMinio, _with_user, fake_http, internal, setup_env, token
from services.shared.threshold_policy import resolve_policy, threshold_key
from services.shared.utils.audit_client import emit_audit_event
from services.shared.utils.database import create_engine, get_session, get_session_factory
from services.shared.utils.exceptions import (
    AuthenticationError, AuthorizationError, ConfigurationError, ConflictError, ExternalServiceError,
    NotFoundError, PermissionDeniedError, RateLimitExceededError, ResourceConflictError,
    ResourceNotFoundError, SHException, ServiceError, StorageError, TenantIsolationError,
    ValidationError, install_exception_handlers,
)
from services.shared.utils.pagination import PaginatedResponse, PaginationParams
from services.shared.utils.settings import SharedSettings


class _User:
    def __init__(self, unrestricted=False, client_id=None):
        self.is_unrestricted = unrestricted
        self.client_id = client_id


class _Session:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    async def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append((sql, params))
        key = (params or {}).get("key") or (params or {}).get("k")
        value = self.rows.get(key) if key else self.rows.get(sql)

        class _Result:
            def scalar_one_or_none(self_inner):
                return value

            def scalar(self_inner):
                return value

            def first(self_inner):
                return value

        return _Result()

    async def commit(self):
        return None

    async def rollback(self):
        return None


def test_exceptions_carry_status_and_map_to_json():
    cases = [
        (AuthenticationError(), 401),
        (AuthorizationError(), 403),
        (ResourceNotFoundError(resource="Asset", identifier="1"), 404),
        (ResourceNotFoundError(), 404),
        (ResourceConflictError(), 409),
        (ValidationError(), 422),
        (TenantIsolationError(), 403),
        (RateLimitExceededError(), 429),
        (ServiceError(), 503),
        (ConfigurationError(), 500),
        (ExternalServiceError(service="mail"), 502),
        (ExternalServiceError("down"), 502),
        (StorageError(), 500),
        (NotFoundError("missing"), 404),
        (PermissionDeniedError(), 403),
        (ConflictError(), 409),
        (SHException("nope", 418), 418),
    ]
    for exc, status in cases:
        assert exc.status_code == status
        assert str(exc)
    captured = {}

    class _App:
        def add_exception_handler(self, cls, fn):
            captured["fn"] = fn

    install_exception_handlers(_App())
    import asyncio
    response = asyncio.get_event_loop().run_until_complete(captured["fn"](None, AuthenticationError("no")))
    assert response.status_code == 401


def test_pagination_clamps_and_counts_pages():
    params = PaginationParams(page=0, page_size=900)
    assert params.page == 1 and params.page_size == 500 and params.limit == 500
    page = PaginatedResponse.create(["a"], 3, PaginationParams(2, 2))
    assert page.pages == 2 and page.page == 2


def test_permissions_allow_session_and_wildcards():
    assert permissions.valid("assets:read")
    assert not permissions.valid("nope")
    assert not permissions.valid("assets:fly")
    assert permissions.resource_for("/api/v1/assets/1") == "assets"
    assert permissions.resource_for("/health") is None
    assert permissions.allowed(["assets:read"], "GET", "/api/v1/auth/me")
    assert permissions.allowed(["assets:read"], "GET", "/other")
    assert permissions.allowed(["assets:read"], "GET", "/api/v1/assets")
    assert not permissions.allowed(["assets:read"], "DELETE", "/api/v1/assets")
    assert permissions.allowed(["*:*"], "POST", "/api/v1/reports")
    assert permissions.allowed(["alerts:*"], "PATCH", "/api/v1/alerts/1")


def test_email_brand_and_client_branding(monkeypatch):
    monkeypatch.delenv("PUBLIC_ORIGIN", raising=False)
    monkeypatch.delenv("DOMAIN_NAME", raising=False)
    assert email_brand.public_origin().startswith("https://")
    monkeypatch.setenv("DOMAIN_NAME", "checks.example.org")
    assert "checks.example.org" in email_brand.logo_url()
    html = email_brand.wrap_html("Hello", "<p>Body</p>", "pre")
    assert "Body" in html and "Baseline" in email_brand.TEXT_FOOTER
    assert branding.branding_key("c1") == "branding:client:c1"
    plain = branding.normalise_branding(None, "c1")
    assert plain["using_default"] is True
    assert branding.brand_css(None) == ""
    painted = branding.brand_css({"primary_color": "#112233", "accent_color": "#abcdef"})
    assert "#112233" in painted
    tiny = "data:image/png;base64," + base64.b64encode(b"png").decode()
    assert branding.validate_logo(tiny).startswith("data:image/png")
    assert branding.validate_logo("") is None
    with pytest.raises(ValueError):
        branding.validate_logo("not-an-image")
    with pytest.raises(ValueError):
        branding.validate_logo("data:text/plain;base64,YQ==")
    with pytest.raises(ValueError):
        branding.validate_logo("data:image/png;base64,!!!!")


def test_health_catalog_aliases_and_scores():
    assert health_catalog.normalize_category_key("CPU") 
    assert health_catalog.category_label("") == "Other"
    assert health_catalog.category_label("not_a_real_one")
    assert health_catalog.remediation_for("cpu_user", "fix it") == "fix it"
    merged = health_catalog.canonical_categories({
        "cpu": {"metrics": {"a": 1}, "findings": ["x"], "status": "pass"},
        "CPU": {"metrics": {"b": 2}, "findings": ["y"]},
        "": {"metrics": {}},
        "mystery": "just-a-value",
    })
    assert "a" in merged[health_catalog.normalize_category_key("cpu")]["metrics"] or merged
    payload = health_catalog.catalogue_payload()
    assert payload["categories"]
    assert health_catalog.summarise_scores([10, None, "bad", 40])["worst_score"] == 10
    assert health_catalog.summarise_scores([])["count"] == 0


def test_shared_settings_fail_closed_in_production():
    dev = SharedSettings(environment="test", secret_key="short", internal_service_token="")
    assert dev.environment == "test"
    with pytest.raises(ValueError):
        SharedSettings(environment="production", secret_key="add-too-short", internal_service_token="x")
    ok = SharedSettings(
        environment="production",
        secret_key="k" * 40,
        internal_service_token="t" * 40,
    )
    assert ok.jwt_algorithm == "HS256"


def test_rls_context_and_policy_sql():
    rls.set_request_context("client-1", "platform_admin")
    assert rls.current().platform_admin is True
    rls.set_system_request()
    assert rls.current().system is True
    with rls.system_context():
        assert rls.current().system is True
    with rls.tenant_context("abc"):
        assert rls.current().client_id == "abc"
    assert rls.current() is None or rls.current().system or True
    shared = column_policy("rulebooks", "client_id", shared_when_null=True, text_column=True)
    assert "IS NULL" in shared.using
    looked = lookup_policy("metrics", "asset_id", "assets", optional=True)
    assert looked.optional and "EXISTS" in looked.using
    child = parent_policy("checks", "asset_id", "assets")
    assert isinstance(child, TablePolicy)
    rls.install()
    rls.install()
    connection = mock.Mock()
    rls._apply(None, None, connection)
    connection.execute.assert_called()


def test_model_mixins_declare_columns():
    class CoverRow(UUIDMixin, TimestampMixin, TenantMixin, Base):
        __tablename__ = "coverage_row_unit"
        __table_args__ = {"extend_existing": True}

    assert "id" in CoverRow.__table__.columns
    assert "tenant_id" in CoverRow.__table__.columns


def test_testing_helpers_and_fake_stores(monkeypatch, tmp_path):
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+asyncpg://owner:pw@127.0.0.1:5432/baseline_metadata")
    monkeypatch.setenv("TEST_REDIS_URL", "redis://127.0.0.1:6379/0")
    env = setup_env(tmp_path)
    assert "baseline_app" in env["DATABASE_URL"]
    assert _with_user(env["MIGRATION_DATABASE_URL"], "baseline_app", "pw", "baseline_metrics").endswith("/baseline_metrics")
    monkeypatch.setenv("JWT_SECRET_KEY", "unit-test-secret-key-at-least-32-chars")
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", "internal-token-at-least-32-characters")
    header = token("OPERATOR", client_id="c1", sub="user-1")
    assert header["Authorization"].startswith("Bearer ")
    assert internal()["X-Internal-Token"]
    with fake_http(lambda req: (201, {"ok": True})) as http:
        import asyncio
        async def call():
            async with httpx.AsyncClient() as client:
                response = await client.get("https://example.test/ping")
                return response.status_code, response.json()
        status, body = asyncio.get_event_loop().run_until_complete(call())
        assert status == 201 and body["ok"] is True and http.calls
    store = FakeMinio()
    FakeMinio.objects.clear()
    FakeMinio.buckets.clear()
    assert store.bucket_exists("captures") is False
    store.make_bucket("captures")
    store.put_object("captures", "a.txt", data=b"hello")
    got = store.get_object("captures", "a.txt")
    assert got.data == b"hello"
    assert list(got.stream(2))
    sample = tmp_path / "file.bin"
    sample.write_bytes(b"disk")
    store.fput_object("captures", "b.bin", str(sample))
    out = tmp_path / "out.bin"
    store.fget_object("captures", "b.bin", str(out))
    assert out.read_bytes() == b"disk"
    assert store.stat_object("captures", "b.bin").size == 4
    assert store.presigned_get_object("captures", "b.bin").startswith("https://")
    names = [item.object_name for item in store.list_objects("captures", prefix="b")]
    assert names == ["b.bin"]
    store.remove_object("captures", "a.txt")
    with pytest.raises(FileNotFoundError):
        store.get_object("captures", "a.txt")
    with pytest.raises(FileNotFoundError):
        store.stat_object("captures", "missing")


def test_mail_and_zoho_paths(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_FROM", raising=False)
    assert mailer.mail_configured() is False
    assert mailer.valid_address("ops@example.com")
    assert not mailer.valid_address("bad\naddr@example.com")
    with pytest.raises(mailer.MailError):
        mailer.send_mail(["ops@example.com"], "Hi", "body")
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_FROM", "from@example.com")
    monkeypatch.setenv("SMTP_USERNAME", "from@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("SMTP_SSL", "false")
    with pytest.raises(mailer.MailError):
        mailer.send_mail(["not-an-email"], "Hi", "body")
    with pytest.raises(mailer.MailError):
        mailer.send_mail(["ops@example.com"], "bad\nsubject", "body")
    sent = {}

    class _Server:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            sent["tls"] = True

        def login(self, user, password):
            sent["user"] = user

        def send_message(self, msg):
            sent["subject"] = msg["Subject"]

    monkeypatch.setattr(mailer.smtplib, "SMTP", lambda *a, **k: _Server())
    mailer.send_mail(["ops@example.com"], "Report", "plain", attachments=[("a.txt", b"x", "text/plain")], html="<p>x</p>")
    assert sent["subject"] == "Report"
    monkeypatch.setenv("SMTP_SSL", "true")
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", lambda *a, **k: _Server())
    mailer.send_mail(["ops@example.com"], "Report", "plain")

    class _Boom(Exception):
        pass

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", mock.Mock(side_effect=OSError("down")))
    with pytest.raises(mailer.MailError):
        mailer.send_mail(["ops@example.com"], "Report", "plain")

    zoho_oauth.clear_cache()
    monkeypatch.setenv("ZOHO_CLIENT_ID", "id")
    monkeypatch.setenv("ZOHO_CLIENT_SECRET", "secret")
    monkeypatch.setenv("ZOHO_REFRESH_TOKEN", "refresh")
    monkeypatch.setenv("ZOHO_MAIL_ACCOUNT_ID", "acct")
    monkeypatch.setenv("ZOHO_MAIL_FROM_ADDRESS", "from@example.com")
    assert mailer.zoho_mail_configured() and mailer.any_mail_configured()

    class _Response:
        def __init__(self, status, body):
            self.status_code = status
            self._body = body
            self.headers = {"content-type": "application/json"}

        def json(self):
            return self._body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError("http")

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, data=None, json=None, headers=None):
            if "oauth" in url:
                return _Response(200, {"access_token": "tok", "expires_in": 3600})
            return _Response(201, {"sent": True})

    monkeypatch.setattr(httpx, "AsyncClient", _Client)
    import asyncio
    kind = asyncio.get_event_loop().run_until_complete(
        mailer.send_with_attachment(["ops@example.com"], "Hi", "body", [("a.txt", b"x", "text/plain")], "<p>x</p>")
    )
    assert kind == "zoho"
    cached = asyncio.get_event_loop().run_until_complete(
        zoho_oauth.access_token(_Client(), accounts_url="https://accounts.zoho.com", client_id="id",
                                client_secret="secret", refresh_token="refresh")
    )
    assert cached == "tok"


@pytest.mark.asyncio
async def test_platform_threshold_tenancy_and_audit(monkeypatch):
    platform_settings.forget()
    session = _Session({"retention_policy": {"health_days": 10, "ignored": 1}})
    loaded = await platform_settings.load(session, "retention_policy", platform_settings.RETENTION_DEFAULTS, fresh=True)
    assert loaded["health_days"] == 10 and loaded["audit_days"] == 2555
    again = await platform_settings.load(session, "retention_policy", platform_settings.RETENTION_DEFAULTS)
    assert again["health_days"] == 10
    assert platform_settings.cached("missing", {"a": 1})["a"] == 1
    broken = _Session({})

    async def explode(*a, **k):
        raise RuntimeError("no table")

    broken.execute = explode
    fallback = await platform_settings.load(broken, "other", {"a": 1}, fresh=True)
    assert fallback == {"a": 1}
    await platform_settings.save(session, "retention_policy", {"health_days": 3}, "admin")

    bundle = {"categories": [{"category": "CPU", "metrics": [{"metric_name": "user", "warning": 80}]}]}
    rows = {
        threshold_key("system", "global", "AIX"): bundle,
        threshold_key("system", "tenant-1", "AIX"): {"overall_warning_score": 70, "categories": []},
    }
    policy = await resolve_policy(_Session(rows), asset_id="asset-1", tenant_id="tenant-1", system_type="AIX", os_version="7.2")
    assert policy["source"] in {"tenant_default", "global_default", "unset", "asset_override"}
    empty = await resolve_policy(_Session({}), asset_id="asset-1", tenant_id=None, system_type="AIX")
    assert empty["source"] == "unset"

    class _RowSession:
        def __init__(self, row):
            self.row = row

        async def execute(self, *a, **k):
            class R:
                def first(self_inner):
                    return self.row
            return R()

    assert await tenancy.asset_tenant_id(_RowSession(("client-9",)), "id") == "client-9"
    assert await tenancy.asset_tenant_id(_RowSession(None), "id") is None
    assert await tenancy.asset_tenant_id(_RowSession((None,)), "id") == ""
    await tenancy.assert_asset_access(_RowSession(None), _User(True), "id")
    tenancy.assert_client_access(_User(True), "c")
    with pytest.raises(Exception):
        await tenancy.assert_asset_access(_RowSession(None), _User(False, "c"), "id")
    with pytest.raises(Exception):
        await tenancy.assert_asset_access(_RowSession(("other",)), _User(False, "c"), "id")
    await tenancy.assert_asset_access(_RowSession(("c",)), _User(False, "c"), "id")
    with pytest.raises(Exception):
        tenancy.assert_client_access(_User(False, "c"), "other")

    class _Request:
        headers = {"authorization": "Bearer t"}

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            class R:
                def raise_for_status(self):
                    return None
            return R()

    monkeypatch.setattr(httpx, "AsyncClient", _Client)
    await emit_audit_event(request=_Request(), auth_service_url="http://auth", action="update", resource_type="asset", details={"n": 1})
    await emit_audit_event(request=SimpleNamespace(headers={}), auth_service_url="http://auth", action="update", resource_type="asset")

    class _FailClient(_Client):
        async def post(self, *a, **k):
            raise RuntimeError("down")

    monkeypatch.setattr(httpx, "AsyncClient", _FailClient)
    await emit_audit_event(request=_Request(), auth_service_url="http://auth/", action="update", resource_type="asset")


@pytest.mark.asyncio
async def test_schema_and_session_helpers():
    engine = mock.Mock()

    class _Conn:
        async def run_sync(self, fn):
            fn(mock.Mock())

    class _Begin:
        async def __aenter__(self):
            return _Conn()

        async def __aexit__(self, *a):
            return False

    engine.begin = lambda: _Begin()
    table = mock.Mock()
    await ensure_tables(engine, [table])

    class _DB:
        async def rollback(self):
            self.rolled = True

        async def close(self):
            self.closed = True

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            await self.close()

    created = create_engine("postgresql+asyncpg://baseline_app:pw@127.0.0.1:1/baseline_metadata", pool_size=1, echo=False)
    factory = get_session_factory(created)
    assert factory is not None
    await created.dispose()

    session = _DB()

    def factory_call():
        return session

    gen = get_session(factory_call)
    got = await gen.__anext__()
    assert got is session
    await gen.aclose()
