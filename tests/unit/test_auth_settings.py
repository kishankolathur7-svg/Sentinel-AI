import pytest
from pydantic import ValidationError

from app.core.config import Settings

AUTH = {"auth_jwks_url": "https://auth.test/jwks.json", "auth_issuer": "https://auth.test"}


def make_settings(**changes):
    return Settings(_env_file=None, app_env="development", dev_auth_enabled=True, **changes)


def test_accepts_the_publishable_key():
    settings = make_settings(auth_public_key="sb_publishable_abc", **AUTH)
    assert settings.auth_public_key == "sb_publishable_abc"


@pytest.mark.parametrize("key", ["sb_secret_abc", "eyJhbGciOiJIUzI1NiJ9.service.role"])
def test_refuses_any_other_key_because_everyone_can_see_this_one(key):
    with pytest.raises(ValidationError, match="sb_publishable_") as error:
        make_settings(auth_public_key=key, **AUTH)
    assert key not in str(error.value)


def test_the_key_alone_is_not_enough():
    with pytest.raises(ValidationError, match="AUTH_ISSUER"):
        make_settings(auth_public_key="sb_publishable_abc")
