import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

API = "/api/v1"


@pytest.fixture
def settings(tmp_path):
    # `_env_file=None` keeps your own `.env` out of the tests.
    return Settings(
        _env_file=None,
        app_env="development",
        dev_auth_enabled=True,
        auth_jwks_url="https://auth.test/jwks.json",
        auth_issuer="https://auth.test",
        auth_audience="authenticated",
        artifact_root=tmp_path / "uploads",
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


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
