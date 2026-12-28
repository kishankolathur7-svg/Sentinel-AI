from datetime import timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth.dependencies import require_role
from app.auth.models import CurrentUser, Role
from app.core.config import Settings
from app.core.errors import ApiError
from app.main import create_app
from app.schemas.common import utc_now

KEY_ID = "test-key"


@pytest.fixture
def signing_key():
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def supabase_token(app, signing_key, monkeypatch):
    """Makes tokens like Supabase does. The API gets the matching public key, not the network."""
    public = jwt.algorithms.ECAlgorithm.to_jwk(signing_key.public_key(), as_dict=True)
    jwks = {"keys": [public | {"kid": KEY_ID, "use": "sig", "alg": "ES256"}]}
    monkeypatch.setattr(app.state.tokens._jwks, "fetch_data", lambda: jwks)

    def _make(key=signing_key, algorithm="ES256", remove=(), **changes):
        claims = {
            "sub": str(uuid4()),
            "iss": "https://auth.test",
            "aud": "authenticated",
            "exp": utc_now() + timedelta(hours=1),
            "role": "authenticated",
        } | changes
        for name in remove:
            del claims[name]
        return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": KEY_ID})

    return _make


def call(client, token):
    return client.get("tasks", headers={"Authorization": f"Bearer {token}"})


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "tasks"),
        ("POST", "tasks"),
        ("GET", f"tasks/{uuid4()}"),
        ("POST", "documents"),
        ("GET", f"documents/{uuid4()}"),
    ],
)
def test_missing_token(client, assert_error, method, path):
    response = client.request(method, path)
    assert_error(response, 401, "AUTH_TOKEN_MISSING")
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_valid_supabase_token(client, supabase_token):
    assert call(client, supabase_token()).status_code == 200


def test_nonsense_token(client, assert_error):
    assert_error(call(client, "not-a-token"), 401, "AUTH_TOKEN_INVALID")


def test_expired_token(client, assert_error, supabase_token):
    token = supabase_token(exp=utc_now() - timedelta(minutes=1))
    assert_error(call(client, token), 401, "AUTH_TOKEN_EXPIRED")


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://evil.test"},
        {"aud": "another-app"},
        {"sub": "not-a-uuid"},
        {"remove": ["exp"]},
        {"remove": ["sub"]},
        {"remove": ["iss"]},
        {"remove": ["aud"]},
    ],
)
def test_wrong_or_missing_claims(client, assert_error, supabase_token, changes):
    assert_error(call(client, supabase_token(**changes)), 401, "AUTH_TOKEN_INVALID")


def test_token_signed_with_another_key(client, assert_error, supabase_token):
    token = supabase_token(key=ec.generate_private_key(ec.SECP256R1()))
    assert_error(call(client, token), 401, "AUTH_TOKEN_INVALID")


def test_forged_dev_token(client, assert_error, supabase_token):
    token = supabase_token(key="a-guessed-secret-" * 3, algorithm="HS256", iss="sentinel-dev")
    assert_error(call(client, token), 401, "AUTH_TOKEN_INVALID")


def test_unsigned_token(client, assert_error, supabase_token):
    token = supabase_token(key=None, algorithm="none")
    assert_error(call(client, token), 401, "AUTH_TOKEN_INVALID")


def test_login_service_down_is_retryable(app, client, assert_error, supabase_token, monkeypatch):
    def fail():
        raise jwt.PyJWKClientConnectionError("offline")

    token = supabase_token()
    monkeypatch.setattr(app.state.tokens._jwks, "fetch_data", fail)
    assert assert_error(call(client, token), 503, "AUTH_UNAVAILABLE")["retryable"] is True


@pytest.mark.parametrize(
    ("claims", "role"),
    [
        ({"app_metadata": {"role": "auditor"}}, Role.AUDITOR),
        ({"app_metadata": {"role": "admin"}}, Role.ADMIN),
        ({}, Role.USER),
        ({"app_metadata": {"role": "superhero"}}, Role.USER),
        # Users can edit user_metadata themselves, so it must never give a role.
        ({"user_metadata": {"role": "admin"}}, Role.USER),
    ],
)
def test_role_comes_only_from_app_metadata(app, supabase_token, claims, role):
    assert app.state.tokens.verify(supabase_token(**claims)).role == role


def test_require_role():
    check = require_role(Role.AUDITOR, Role.ADMIN)
    auditor = CurrentUser(uuid4(), Role.AUDITOR)
    assert check(auditor) == auditor
    with pytest.raises(ApiError) as error:
        check(CurrentUser(uuid4(), Role.USER))
    assert error.value.status_code == 403


SUPABASE = {"auth_jwks_url": "https://auth.test/jwks.json", "auth_issuer": "https://auth.test"}


def test_production_refuses_to_start_with_dev_login():
    with pytest.raises(ValidationError, match="DEV_AUTH_ENABLED must be false"):
        Settings(_env_file=None, app_env="production", dev_auth_enabled=True, **SUPABASE)


def test_missing_app_env_counts_as_production(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    with pytest.raises(ValidationError, match="DEV_AUTH_ENABLED must be false"):
        Settings(_env_file=None, dev_auth_enabled=True, **SUPABASE)


@pytest.mark.parametrize(
    "auth",
    [
        {},
        {"auth_jwks_url": "https://auth.test/jwks.json"},
        SUPABASE | {"auth_jwks_url": "http://auth.test/jwks.json"},
    ],
)
def test_production_needs_complete_and_safe_auth_settings(auth):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            dev_auth_enabled=False,
            database_url="postgresql://unused.test/none",
            **auth,
        )


def test_dev_login_and_dev_tokens_do_nothing_when_off(login, assert_error):
    dev_token_headers = login("admin")
    production = create_app(
        Settings(
            _env_file=None,
            app_env="production",
            dev_auth_enabled=False,
            database_url="postgresql://unused.test/none",
            **SUPABASE,
        )
    )
    client = TestClient(production, base_url="http://test/api/v1/")
    assert_error(client.post("dev/login", json={"username": "alice"}), 404, "NOT_FOUND")
    assert_error(client.get("tasks", headers=dev_token_headers), 401, "AUTH_TOKEN_INVALID")


def test_dev_login_only_knows_the_listed_users(client, assert_error):
    response = client.post("dev/login", json={"username": "root"})
    assert_error(response, 422, "VALIDATION_ERROR")
