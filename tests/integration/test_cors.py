"""When the website has another address than the API, browsers ask the API for permission."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app, stop_background_work

WEBSITE = "https://sentinel.example.com"


@pytest.fixture
def make_client(tmp_path):
    apps = []

    def _make(**settings):
        app = create_app(
            Settings(
                _env_file=None,
                app_env="development",
                dev_auth_enabled=True,
                artifact_root=tmp_path,
                **settings,
            )
        )
        apps.append(app)
        return TestClient(app, base_url="http://test/api/v1/")

    yield _make
    for app in apps:
        stop_background_work(app)


def ask(client, origin, method="DELETE"):
    headers = {
        "Origin": origin,
        "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
    }
    return client.options("tasks", headers=headers)


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_the_website_may_call_the_api(make_client, method):
    client = make_client(website_origins=f"{WEBSITE}/, http://localhost:5173")
    for origin in (WEBSITE, "http://localhost:5173"):
        answer = ask(client, origin, method)
        assert answer.status_code == 200
        assert answer.headers["Access-Control-Allow-Origin"] == origin


def test_errors_can_be_read_by_the_website_too(make_client):
    client = make_client(website_origins=WEBSITE)
    answer = client.get("tasks", headers={"Origin": WEBSITE})
    assert answer.status_code == 401
    assert answer.headers["Access-Control-Allow-Origin"] == WEBSITE
    assert answer.headers["Access-Control-Expose-Headers"] == "X-Trace-Id"


@pytest.mark.parametrize("origins", ["", WEBSITE])
def test_other_websites_may_not(make_client, origins):
    client = make_client(website_origins=origins)
    assert "Access-Control-Allow-Origin" not in ask(client, "https://evil.example").headers
    answer = client.get("health", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in answer.headers


@pytest.mark.parametrize(
    "origins", ["*", "sentinel.example.com", f"{WEBSITE}/app", "https://*.example.com"]
)
def test_a_wrong_address_is_refused_at_the_start(origins):
    with pytest.raises(ValidationError, match="WEBSITE_ORIGINS"):
        Settings(
            _env_file=None, app_env="development", dev_auth_enabled=True, website_origins=origins
        )


def test_production_needs_https():
    with pytest.raises(ValidationError, match="must start with https"):
        Settings(
            _env_file=None,
            database_url="postgresql://x",
            auth_jwks_url="https://a.test/jwks",
            auth_issuer="https://a.test",
            website_origins="http://sentinel.example.com",
        )
