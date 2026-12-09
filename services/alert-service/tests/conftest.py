"""alert-service tests against real PostgreSQL/Redis as baseline_app (RLS on).
MinIO and calls to other services are faked."""
import sys
from pathlib import Path
from unittest import mock

import pytest

SERVICE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SERVICE), str(SERVICE.parents[1])]

from services.shared import testing  # noqa: E402

testing.setup_env(SERVICE)
# The repo's minio/ init-script directory is a namespace package. Alert does
# not install the MinIO library, so the patch has to create the attribute.
mock.patch("minio.Minio", testing.FakeMinio, create=True).start()


def pytest_sessionstart(session):
    import app.migrate as migrate

    testing.reset_and_migrate(migrate, before=("core-service",))


@pytest.fixture(autouse=True)
def peers():
    """Other services answer 200 {} unless a test says otherwise."""
    with testing.fake_http() as f:
        yield f


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    async def idle(*a, **k):
        return None

    with mock.patch("app.services.escalation_worker.escalation_loop", idle), \
            mock.patch("app.services.metric_worker.metric_eval_loop", idle), \
            TestClient(app, base_url="https://testserver") as c:
        yield c
