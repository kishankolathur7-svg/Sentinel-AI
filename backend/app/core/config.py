"""Settings, read from environment variables or the `.env` file in the project root."""

from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_ignore_empty=True,  # `AUTH_ISSUER=` counts as "not set"
        extra="ignore",  # `.env` also holds settings for other modules
        hide_input_in_errors=True,  # an error must not print the database password
    )

    # Production is the default, so forgetting this setting can never switch on dev features.
    app_env: Literal["development", "production"] = "production"
    dev_auth_enabled: bool = False

    auth_jwks_url: str | None = None
    auth_issuer: str | None = None
    auth_audience: str = "authenticated"
    # The website gets this key from the API, so everyone can see it.
    auth_public_key: str | None = None

    # Without it, data is kept in memory and lost on restart.
    database_url: str | None = Field(default=None, repr=False)

    artifact_root: Path = Path("uploads")

    @model_validator(mode="after")
    def check_auth(self) -> Self:
        if self.app_env == "production" and self.dev_auth_enabled:
            raise ValueError("DEV_AUTH_ENABLED must be false when APP_ENV is production")

        if bool(self.auth_jwks_url) != bool(self.auth_issuer):
            raise ValueError("Set both AUTH_JWKS_URL and AUTH_ISSUER, or neither")
        if not self.auth_jwks_url and not self.dev_auth_enabled:
            raise ValueError(
                "Nobody could log in. Set AUTH_JWKS_URL and AUTH_ISSUER, or for local work set "
                "APP_ENV=development and DEV_AUTH_ENABLED=true"
            )
        if (
            self.app_env == "production"
            and self.auth_jwks_url
            and not self.auth_jwks_url.startswith("https://")
        ):
            raise ValueError("AUTH_JWKS_URL must start with https:// in production")
        if self.auth_public_key:
            if not self.auth_issuer:
                raise ValueError("AUTH_PUBLIC_KEY also needs AUTH_JWKS_URL and AUTH_ISSUER")
            if not self.auth_public_key.startswith("sb_publishable_"):
                raise ValueError(
                    "AUTH_PUBLIC_KEY must be the key that starts with sb_publishable_. "
                    "Everyone can see it, so never use a secret key here"
                )
        return self

    @model_validator(mode="after")
    def check_database(self) -> Self:
        if self.app_env == "production" and not self.database_url:
            raise ValueError("Set DATABASE_URL. Without it, production would lose all data")
        return self

    @property
    def artifact_path(self) -> Path:
        """A relative ARTIFACT_ROOT starts at the project root, wherever you run the API from."""
        return PROJECT_ROOT / self.artifact_root
