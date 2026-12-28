import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.database.engine import make_engine
from app.main import create_app

AUTH = {"auth_jwks_url": "https://auth.test/jwks.json", "auth_issuer": "https://auth.test"}


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_accepts_the_address_the_way_supabase_shows_it(scheme):
    engine = make_engine(f"{scheme}://me:secret@db.test:5432/postgres?sslmode=require")
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.url.host == "db.test"
    assert engine.url.query["sslmode"] == "require"


def test_production_needs_a_database():
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(_env_file=None, app_env="production", database_url=None, **AUTH)


def test_the_password_is_not_shown_when_a_setting_is_wrong():
    with pytest.raises(ValidationError) as error:
        Settings(
            _env_file=None,
            app_env="production",
            dev_auth_enabled=True,
            database_url="postgresql://me:secret@db.test/postgres",
        )
    assert "secret" not in str(error.value)


def test_the_password_is_not_shown_when_settings_are_printed():
    settings = Settings(
        _env_file=None,
        app_env="development",
        dev_auth_enabled=True,
        database_url="postgresql://me:secret@db.test/postgres",
    )
    assert "secret" not in repr(settings)


def test_an_unreachable_database_is_reported_clearly(tmp_path, assert_error):
    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            dev_auth_enabled=True,
            database_url="postgresql://me:secret@127.0.0.1:1/none",
            artifact_root=tmp_path,
        )
    )
    client = TestClient(app, base_url="http://test/api/v1/", raise_server_exceptions=False)
    token = client.post("dev/login", json={"username": "alice"}).json()["access_token"]
    response = client.get("tasks", headers={"Authorization": f"Bearer {token}"})
    error = assert_error(response, 503, "DATABASE_UNAVAILABLE")
    assert error["retryable"] is True
    assert "secret" not in response.text
