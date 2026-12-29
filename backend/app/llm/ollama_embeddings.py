"""Ollama local embedding model gateway."""

import json
import math
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.core.config import Settings
from app.core.interfaces import Embedder, EmbeddingResponse


class OllamaEmbeddingConfigurationError(RuntimeError):
    """Raised when Ollama embedding configuration is invalid."""


class OllamaEmbeddingProviderError(RuntimeError):
    """Raised when the Ollama embedding request fails."""


class OllamaEmbedder(Embedder):
    """Generate text embeddings using a locally running Ollama model."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def embed(self, text: str) -> EmbeddingResponse:
        """Convert text into a numerical embedding vector."""

        if not text.strip():
            raise ValueError("Text cannot be empty")

        if not self.settings.embedding_model:
            raise OllamaEmbeddingConfigurationError("EMBEDDING_MODEL is not configured")

        base_url = self.settings.ollama_base_url.rstrip("/")
        parsed_url = urlparse(base_url)

        if (
            parsed_url.scheme not in {"http", "https"}
            or not parsed_url.netloc
            or parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise OllamaEmbeddingConfigurationError(
                "OLLAMA_BASE_URL must be a valid HTTP or HTTPS URL"
            )

        url = base_url + "/api/embeddings"

        payload = {
            "model": self.settings.embedding_model,
            "prompt": text,
        }

        request = Request(  # noqa: S310
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(  # noqa: S310
                request,
                timeout=self.settings.llm_timeout_seconds,
            ) as response:
                result = json.loads(response.read().decode("utf-8"))

        except HTTPError as exc:
            exc.close()
            raise OllamaEmbeddingProviderError(f"Ollama returned HTTP {exc.code}") from exc

        except (URLError, TimeoutError) as exc:
            raise OllamaEmbeddingProviderError(
                "Could not connect to Ollama. Check that Ollama is running."
            ) from exc

        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise OllamaEmbeddingProviderError("Ollama returned invalid JSON") from exc

        try:
            if not isinstance(result, dict):
                raise ValueError("Response must be an object")

            vector = result["embedding"]

            if not isinstance(vector, list) or not vector:
                raise ValueError("Embedding must be a non-empty list")

            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in vector
            ):
                raise ValueError("Embedding contains invalid numbers")

        except (KeyError, TypeError, ValueError) as exc:
            raise OllamaEmbeddingProviderError(
                "Ollama returned an unexpected embedding response"
            ) from exc

        return EmbeddingResponse(
            vector=vector,
            model=self.settings.embedding_model,
            is_mock=False,
        )
