"""auth-service integration tests against real PostgreSQL and Redis.

Set TEST_DATABASE_URL (owner asyncpg URL to an empty database) and
TEST_REDIS_URL. `make test` starts throwaway containers for both. The app
runs as the non-owner role baseline_app, so RLS is exercised as in production.
"""
import sys
from pathlib import Path

import pytest

SERVICE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SERVICE), str(SERVICE.parents[1])]

from services.shared import testing  # noqa: E402

testing.setup_env(SERVICE)


def pytest_sessionstart(session):
    import app.migrate as migrate

    testing.reset_and_migrate(migrate)


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, base_url="https://testserver") as c:
        yield c


@pytest.fixture(scope="session")
def settings():
    from app.config import settings as s

    return s
