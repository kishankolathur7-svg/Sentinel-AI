"""Settings, read from environment variables or the `.env` file in the project root."""

import re
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Application environment
    app_env: Literal["development", "production"] = "production"
    dev_auth_enabled: bool = False

    # Only when the website has another address than the API. Comma-separated, for example
    # https://sentinel.example.com
    website_origins: str = ""

    # Authentication
    auth_jwks_url: str | None = None
    auth_issuer: str | None = None
    auth_audience: str = "authenticated"
    # The website gets this key from the API, so everyone can see it.
    auth_public_key: str | None = None

    # Database
    database_url: str | None = Field(default=None, repr=False)

    # --- Generative AI (P2) ---
    llm_provider: str = "openai"
    llm_model: str | None = None
    llm_api_key: str | None = Field(default=None, repr=False)
    llm_api_base_url: str = "https://api.openai.com/v1"
    llm_timeout_seconds: int = Field(default=120, gt=0)

    # --- Embeddings (P2) ---
    embedding_model: str | None = None

    # --- Local AI (Ollama) ---
    ollama_base_url: str = "http://localhost:11434"

    # File storage
    artifact_root: Path = Path("uploads")

    @model_validator(mode="after")
    def check_auth(self) -> Self:
        if self.app_env == "production" and self.dev_auth_enabled:
            raise ValueError("DEV_AUTH_ENABLED must be false when APP_ENV is production")

        if bool(self.auth_jwks_url) != bool(self.auth_issuer):
            raise ValueError("Set both AUTH_JWKS_URL and AUTH_ISSUER, or neither")

        if not self.auth_jwks_url and not self.dev_auth_enabled:
            raise ValueError(
                "Nobody could log in. Set AUTH_JWKS_URL and AUTH_ISSUER, "
                "or for local work set APP_ENV=development and "
                "DEV_AUTH_ENABLED=true"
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

    @model_validator(mode="after")
    def check_website_origins(self) -> Self:
        for origin in self.website_origin_list:
            if not re.fullmatch(r"https?://[\w.-]+(:\d+)?", origin):
                raise ValueError(
                    "WEBSITE_ORIGINS needs addresses like https://sentinel.example.com, "
                    "separated by commas, without a path or *"
                )
            if self.app_env == "production" and not origin.startswith("https://"):
                raise ValueError("WEBSITE_ORIGINS must start with https:// in production")
        return self

    @property
    def website_origin_list(self) -> list[str]:
        origins = (origin.strip().rstrip("/") for origin in self.website_origins.split(","))
        return [origin for origin in origins if origin]

    @property
    def artifact_path(self) -> Path:
        """Resolve relative artifact paths from the project root."""
        return PROJECT_ROOT / self.artifact_root
