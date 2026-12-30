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
        """Generate an embedding for a single text."""

        if not isinstance(text, str) or not text.strip():
            raise ValueError("Text cannot be empty")

        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[EmbeddingResponse]:
        """Generate embeddings for multiple texts in one API request."""

        if not texts:
            return []

        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Texts cannot contain empty values")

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
            "input": texts,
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
            exc.close()
            raise EmbeddingProviderError(f"Embedding provider returned HTTP {exc.code}") from exc

        except (URLError, TimeoutError) as exc:
            raise EmbeddingProviderError("Could not connect to the embedding provider") from exc

        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise EmbeddingProviderError("Embedding provider returned invalid JSON") from exc

        try:
            if not isinstance(result, dict):
                raise ValueError("Response must be an object")

            data = result["data"]

            if not isinstance(data, list) or len(data) != len(texts):
                raise ValueError("Unexpected number of embeddings")

            model = result.get("model", self.settings.embedding_model)

            if not isinstance(model, str) or not model.strip():
                raise ValueError("Invalid embedding model name")

            ordered_data: list[list[float] | None] = [None] * len(texts)

            for position, item in enumerate(data):
                if not isinstance(item, dict):
                    raise ValueError("Invalid embedding item")

                # Some compatible providers omit the index field.
                # In that case, use the response order.
                index = item.get("index", position)
                vector = item["embedding"]

                if (
                    isinstance(index, bool)
                    or not isinstance(index, int)
                    or index < 0
                    or index >= len(texts)
                    or ordered_data[index] is not None
                ):
                    raise ValueError("Invalid embedding index")

                if not isinstance(vector, list) or not vector:
                    raise ValueError("Invalid embedding vector")

                if any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not isfinite(value)
                    for value in vector
                ):
                    raise ValueError("Embedding contains invalid numbers")

                ordered_data[index] = [float(value) for value in vector]

            if any(vector is None for vector in ordered_data):
                raise ValueError("Missing embedding result")

        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingProviderError(
                "Embedding provider returned an unexpected response"
            ) from exc

        return [
            EmbeddingResponse(
                vector=vector,
                model=model,
                is_mock=False,
            )
            for vector in ordered_data
            if vector is not None
        ]
