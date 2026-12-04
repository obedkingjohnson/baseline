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

    from unittest import mock

    from app.main import app

    # Never reach a real MinIO from unit tests.
    with mock.patch("minio.Minio.bucket_exists", return_value=True), TestClient(app, base_url="https://testserver") as c:
        yield c
