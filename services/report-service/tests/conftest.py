"""report-service tests against real PostgreSQL/Redis as baseline_app (RLS on).
MinIO, Celery and SMTP are faked."""
import sys
from pathlib import Path
from unittest import mock

import pytest

SERVICE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SERVICE), str(SERVICE.parents[1])]

from services.shared import testing  # noqa: E402

testing.setup_env(SERVICE)
mock.patch("minio.Minio", testing.FakeMinio).start()


def pytest_sessionstart(session):
    import app.migrate as migrate

    testing.reset_and_migrate(migrate, before=("core-service", "upload-service", "alert-service", "auth-service",
                                              "analytics-service"))


@pytest.fixture(autouse=True)
def peers():
    with testing.fake_http() as f:
        yield f


@pytest.fixture(autouse=True)
def celery_sent():
    with mock.patch("app.tasks.report_tasks.generate_report_task.apply_async") as m:
        yield m


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, base_url="https://testserver") as c:
        yield c
