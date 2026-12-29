"""OpenAI-compatible text embedding provider."""

import json
from math import isfinite
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.core.config import Settings
from app.core.interfaces import Embedder, EmbeddingResponse


class EmbeddingConfigurationError(RuntimeError):
    """Raised when embedding configuration is missing or invalid."""


class EmbeddingProviderError(RuntimeError):
    """Raised when the embedding provider request fails."""


class OpenAICompatibleEmbedder(Embedder):
    """Generate text embeddings using an OpenAI-compatible API."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def embed(self, text: str) -> EmbeddingResponse:
        """Convert text into a numerical embedding vector."""

        if not text.strip():
            raise ValueError("Text cannot be empty")

        if not self.settings.llm_api_key:
            raise EmbeddingConfigurationError("LLM_API_KEY is not configured")

        if not self.settings.embedding_model:
            raise EmbeddingConfigurationError("EMBEDDING_MODEL is not configured")

        base_url = self.settings.llm_api_base_url.rstrip("/")
        parsed_url = urlparse(base_url)

        if parsed_url.scheme != "https" or not parsed_url.netloc:
            raise EmbeddingConfigurationError("Embedding API base URL must be a valid HTTPS URL")

        url = base_url + "/embeddings"

        payload = {
            "model": self.settings.embedding_model,
            "input": text,
        }

        request = Request(  # noqa: S310
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.settings.llm_api_key}",
            },
            method="POST",
        )

        try:
            with urlopen(  # noqa: S310
                request,
                timeout=self.settings.llm_timeout_seconds,
            ) as response:
                result = json.loads(response.read().decode("utf-8"))

        except HTTPError as exc:
            raise EmbeddingProviderError(f"Embedding provider returned HTTP {exc.code}") from exc

        except (URLError, TimeoutError) as exc:
            raise EmbeddingProviderError("Could not connect to the embedding provider") from exc

        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise EmbeddingProviderError("Embedding provider returned invalid JSON") from exc

        try:
            vector = result["data"][0]["embedding"]
            model = result.get(
                "model",
                self.settings.embedding_model,
            )

            if not isinstance(vector, list) or not vector:
                raise ValueError("Invalid embedding vector")

            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                for value in vector
            ):
                raise ValueError("Embedding values must be finite numbers")

            if not isinstance(model, str) or not model.strip():
                raise ValueError("Invalid embedding model name")

        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise EmbeddingProviderError(
                "Embedding provider returned an unexpected response"
            ) from exc

        return EmbeddingResponse(
            vector=[float(value) for value in vector],
            model=model,
            is_mock=False,
        )
