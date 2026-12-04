"""Test harness shared by the service test suites.

Tests run against a real PostgreSQL (TEST_DATABASE_URL, an owner/superuser
URL to an empty ``baseline_metadata`` database) and Redis (TEST_REDIS_URL).
Each suite resets the schema, runs its service's ``app.migrate`` as the
owner, and then talks to the app as the non-owner role ``baseline_app`` so the
row-level security policies are exercised exactly as in production.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse, urlunparse

ROOT = Path(__file__).resolve().parents[2]


def _with_user(url: str, user: str, password: str, db: str | None = None) -> str:
    u = urlparse(url)
    netloc = f"{user}:{password}@{u.hostname}:{u.port or 5432}"
    path = f"/{db}" if db else u.path
    return urlunparse(u._replace(netloc=netloc, path=path))


def setup_env(service_dir: Path) -> dict:
    """Point a service at the test database as baseline_app. Call before importing app."""
    owner = os.environ["TEST_DATABASE_URL"]
    redis = os.environ["TEST_REDIS_URL"]
    app_pw = os.environ.setdefault("APP_DB_PASSWORD", secrets.token_hex(16))
    app_url = _with_user(owner, "baseline_app", app_pw)
    metrics_owner = _with_user(owner, urlparse(owner).username, urlparse(owner).password,
                               "baseline_metrics")
    sys.path[:0] = [str(service_dir), str(ROOT)]
    env = dict(
        ENVIRONMENT="test", AUTH_ENVIRONMENT="test",
        PYTHONPATH=os.pathsep.join([str(service_dir), str(ROOT)]),
        MIGRATION_DATABASE_URL=owner,
        MIGRATION_METRICS_DATABASE_URL=metrics_owner,
        DATABASE_URL=app_url, AUTH_DATABASE_URL=app_url,
        METRICS_DATABASE_URL=_with_user(owner, "baseline_app", app_pw, "baseline_metrics"),
        JWT_SECRET_KEY=os.environ.get("JWT_SECRET_KEY") or secrets.token_urlsafe(48),
        MFA_ENCRYPTION_KEY=secrets.token_urlsafe(48),
        INTERNAL_SERVICE_TOKEN=os.environ.get("INTERNAL_SERVICE_TOKEN") or secrets.token_urlsafe(48),
        SESSION_REDIS_URL=redis, REDIS_URL=redis, CELERY_BROKER_URL=redis,
        CELERY_RESULT_BACKEND=redis,
        AUTH_FRONTEND_URL="https://app.test",
        AUTH_MICROSOFT_TENANT_ID="tenant", AUTH_MICROSOFT_CLIENT_ID="client",
        AUTH_MICROSOFT_CLIENT_SECRET="not-a-real-secret",
        AUTH_MICROSOFT_REDIRECT_URI="https://app.test/api/v1/auth/microsoft/callback",
        CORS_ORIGINS='["https://app.test"]',
        MINIO_ENDPOINT="minio.invalid:9000", MINIO_ROOT_USER="test", MINIO_ROOT_PASSWORD="test-password",
    )
    ru = urlparse(redis)
    env.update(REDIS_HOST=ru.hostname, REDIS_PORT=str(ru.port or 6379), REDIS_DB="0")
    os.environ.update(env)
    os.environ["SECRET_KEY"] = os.environ["JWT_SECRET_KEY"]
    os.environ["AUTH_SECRET_KEY"] = os.environ["JWT_SECRET_KEY"]
    return env


async def _reset(owner: str) -> None:
    import asyncpg

    for db in ("baseline_metadata", "baseline_metrics"):
        last_error: BaseException | None = None
        for attempt in range(5):
            conn = await asyncpg.connect(_with_user(owner, urlparse(owner).username,
                                                    urlparse(owner).password, db).replace("+asyncpg", ""))
            try:
                # TimescaleDB's background jobs take locks while this drops the
                # schema. A deadlock here is transient; the next attempt lands
                # after the job has released them.
                await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
                                   " CREATE EXTENSION IF NOT EXISTS pgcrypto;")
                last_error = None
                break
            except asyncpg.DeadlockDetectedError as exc:
                last_error = exc
                await asyncio.sleep(0.4 * (attempt + 1))
            finally:
                await conn.close()
        if last_error is not None:
            raise last_error


def migrate_service(service: str) -> None:
    """Run another service's ``python -m app.migrate`` (its tables are needed
    here, e.g. core's ``assets``) in a subprocess so the two ``app``
    packages never collide."""
    import subprocess

    d = ROOT / "services" / service
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(d), str(ROOT)]))
    subprocess.run([sys.executable, "-m", "app.migrate"], cwd=d, env=env, check=True,
                   capture_output=True)


def reset_and_migrate(*migrate_modules, before: tuple = ()) -> None:
    """Reset both databases, run ``before`` services' migrations, then each
    given ``app.migrate``-style module in-process."""
    import redis as redis_sync

    from services.shared.migrate import migrate_database

    redis_sync.from_url(os.environ["TEST_REDIS_URL"]).flushdb()
    owner = os.environ["MIGRATION_DATABASE_URL"]

    async def reset():
        await _reset(owner)

    async def own():
        for mod in migrate_modules:
            schema = getattr(mod, "schema", None) or getattr(mod, "metadata_schema")
            await migrate_database(owner, schema, mod.POLICIES)
            if hasattr(mod, "metrics_schema"):
                murl = os.environ["MIGRATION_METRICS_DATABASE_URL"]
                await migrate_database(murl, mod.metrics_schema, getattr(mod, "METRICS_POLICIES", []))
                if hasattr(mod, "lock_down_metrics"):
                    await mod.lock_down_metrics(murl)

    asyncio.run(reset())
    for svc in before:
        migrate_service(svc)
    asyncio.run(own())


def token(role: str = "PLATFORM_ADMIN", client_id: str | None = None, sub: str | None = None,
          **extra) -> dict:
    """Authorization header with a valid access token for the test secret."""
    import uuid

    from services.shared.security import create_access_token

    data = {"sub": sub or str(uuid.uuid4()), "role": role, "type": "access",
            "email": f"{role.lower()}@example.com", **extra}
    if client_id:
        data["client_id"] = str(client_id)
    return {"Authorization": "Bearer " + create_access_token(data, os.environ["JWT_SECRET_KEY"])}


def internal() -> dict:
    return {"X-Internal-Token": os.environ["INTERNAL_SERVICE_TOKEN"]}


def owner_sql(sql: str, *args, db: str = "baseline_metadata", fetch: bool = False):
    """Run SQL as the owner (bypasses the app and RLS), for seeding and asserts."""
    import asyncpg

    owner = os.environ["MIGRATION_DATABASE_URL"]
    url = _with_user(owner, urlparse(owner).username, urlparse(owner).password, db)

    async def go():
        conn = await asyncpg.connect(url.replace("+asyncpg", ""))
        try:
            return await (conn.fetch(sql, *args) if fetch else conn.execute(sql, *args))
        finally:
            await conn.close()

    return asyncio.run(go())


class fake_http:
    """Patch outbound ``httpx.AsyncClient`` calls (service-to-service, Graph,
    Twilio, Zoho...). ``handler(request) -> (status, json_body)``; every call
    is recorded on ``.calls``."""

    def __init__(self, handler=None):
        self.handler = handler or (lambda req: (200, {}))
        self.calls = []

    def __enter__(self):
        import json as _json
        from unittest import mock

        import httpx

        async def send(client, request, *a, **k):
            self.calls.append(request)
            status, body = self.handler(request)
            content = body if isinstance(body, (bytes, str)) else _json.dumps(body)
            return httpx.Response(status, content=content, request=request,
                                  headers={"content-type": "application/json"})

        self._p = mock.patch("httpx.AsyncClient.send", send)
        self._p.start()
        return self

    def __exit__(self, *exc):
        self._p.stop()


class FakeMinio:
    """In-memory stand-in for the MinIO client."""

    objects: dict = {}   # shared by every instance, like one real server
    buckets: set = set()

    def __init__(self, *a, **k):
        pass

    def bucket_exists(self, b): return b in self.buckets
    def make_bucket(self, b): self.buckets.add(b)

    @staticmethod
    def _bn(a, k):
        a = list(a)
        bucket = k.pop("bucket_name", None) or a.pop(0)
        name = k.pop("object_name", None) or a.pop(0)
        return bucket, name, a, k

    def put_object(self, *a, **k):
        bucket, name, a, k = self._bn(a, k)
        data = k.get("data", a[0] if a else b"")
        self.objects[(bucket, name)] = data.read() if hasattr(data, "read") else bytes(data)

    def fput_object(self, *a, **k):
        bucket, name, a, k = self._bn(a, k)
        self.objects[(bucket, name)] = open(k.get("file_path", a[0] if a else ""), "rb").read()

    def get_object(self, *a, **k):
        bucket, name, a, k = self._bn(a, k)
        import io

        if (bucket, name) not in self.objects:
            raise FileNotFoundError(name)
        data = self.objects[(bucket, name)]

        class R(io.BytesIO):
            headers = {"Content-Type": "text/plain"}
            def release_conn(self): pass
            def stream(self, n=32768):
                while chunk := self.read(n):
                    yield chunk
            @property
            def data(self): return self.getvalue()
        return R(data)

    def fget_object(self, *a, **k):
        bucket, name, a, k = self._bn(a, k)
        open(k.get("file_path", a[0] if a else ""), "wb").write(self.objects[(bucket, name)])

    def stat_object(self, *a, **k):
        bucket, name, a, k = self._bn(a, k)
        if (bucket, name) not in self.objects:
            raise FileNotFoundError(name)
        class S: size = len(self.objects[(bucket, name)])
        return S()

    def remove_object(self, *a, **k):
        bucket, name, a, k = self._bn(a, k)
        self.objects.pop((bucket, name), None)

    def list_objects(self, bucket, prefix="", recursive=False, **k):
        class O:
            def __init__(s, n): s.object_name = n
        return [O(n) for (b, n) in list(self.objects) if b == bucket and n.startswith(prefix)]

    def presigned_get_object(self, *a, **k):
        bucket, name, a, k = self._bn(a, k)
        return f"https://minio.test/{bucket}/{name}"
