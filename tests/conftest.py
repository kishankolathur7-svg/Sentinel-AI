"""Shared test helpers.

API tests run twice: with data in memory and, when TEST_DATABASE_URL is set, on PostgreSQL.
The tests EMPTY that database, so it must be a throwaway one on this computer.
"""

import os
import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.database.engine import make_engine
from app.database.tables import metadata
from app.main import create_app, stop_background_work

API = "/api/v1"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
BACKEND = Path(__file__).resolve().parents[1] / "backend"


@pytest.fixture(scope="session")
def alembic_config():
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    if make_url(TEST_DATABASE_URL).host not in ("localhost", "127.0.0.1"):
        pytest.exit("TEST_DATABASE_URL must be on this computer: the tests empty it", 1)
    config = Config(BACKEND / "alembic.ini")
    config.attributes["database_url"] = TEST_DATABASE_URL
    command.upgrade(config, "head")
    return config


@pytest.fixture(scope="session")
def cleaning_engine(alembic_config):
    """One connection for the whole run, because opening one for every test is slow."""
    engine = make_engine(TEST_DATABASE_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def postgres_url(cleaning_engine):
    """An empty database that has all tables."""
    with cleaning_engine.begin() as db:
        # Audit events cannot be deleted, not even here, without switching that rule off first.
        db.execute(text("ALTER TABLE app.audit_events DISABLE TRIGGER USER"))
        for table in reversed(metadata.sorted_tables):  # much faster than TRUNCATE
            db.execute(table.delete())
        db.execute(text("ALTER TABLE app.audit_events ENABLE TRIGGER USER"))
    return TEST_DATABASE_URL


@pytest.fixture(params=["memory", "postgres"])
def database_url(request):
    return request.getfixturevalue("postgres_url") if request.param == "postgres" else None


@pytest.fixture
def settings(tmp_path, database_url):
    # `_env_file=None` keeps your own `.env` out of the tests.
    return Settings(
        _env_file=None,
        app_env="development",
        dev_auth_enabled=True,
        auth_jwks_url="https://auth.test/jwks.json",
        auth_issuer="https://auth.test",
        auth_audience="authenticated",
        artifact_root=tmp_path / "uploads",
        database_url=database_url,
    )


@pytest.fixture
def app(settings):
    app = create_app(settings)
    yield app
    stop_background_work(app)
    if app.state.engine:
        app.state.engine.dispose()


@pytest.fixture
def client(app):
    # False: turn crashes into a 500 answer, like a real server does.
    return TestClient(app, base_url=f"http://test{API}/", raise_server_exceptions=False)


@pytest.fixture
def login(client):
    """login("alice") returns the headers that Alice's requests need."""

    def _login(username):
        response = client.post("dev/login", json={"username": username})
        assert response.status_code == 200
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login


@pytest.fixture
def alice(login):
    return login("alice")


@pytest.fixture
def bob(login):
    return login("bob")


@pytest.fixture
def upload(client):
    def _upload(headers, name="sales.csv", content=b"month,total\nJan,10\n", mime="text/csv"):
        return client.post("documents", headers=headers, files={"file": (name, content, mime)})

    return _upload


@pytest.fixture
def create_task(client):
    def _create(headers, key="key-1", **body):
        body = {"request": "Summarise this file"} | body
        return client.post("tasks", headers=headers | {"Idempotency-Key": key}, json=body)

    return _create


@pytest.fixture
def finished(client):
    """Ask for a task again until it is done, like the website does."""

    def _finished(headers, response):
        assert response.status_code == 202, response.text
        for _ in range(500):
            task = client.get(f"tasks/{response.json()['id']}", headers=headers).json()
            if task["completed_at"]:
                return task
            time.sleep(0.02)
        raise AssertionError(f"The task did not finish: {task}")

    return _finished


@pytest.fixture
def assert_error():
    """Check the status, the code and the exact shape of the shared error format."""

    def _assert(response, status, code):
        assert response.status_code == status, response.text
        assert set(response.json()) == {"error"}
        error = response.json()["error"]
        assert set(error) == {"code", "message", "trace_id", "retryable"}
        assert error["code"] == code
        assert error["message"]
        assert isinstance(error["retryable"], bool)
        assert error["trace_id"] == response.headers["X-Trace-Id"]
        return error

    return _assert
