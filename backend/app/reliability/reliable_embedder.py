"""Reliability adapter for P2 embedding providers."""

from math import isfinite
from urllib.error import URLError

from app.core.interfaces import Embedder, EmbeddingResponse
from app.llm.embeddings import (
    EmbeddingConfigurationError,
    EmbeddingProviderError,
)
from app.llm.ollama_embeddings import (
    OllamaEmbeddingConfigurationError,
    OllamaEmbeddingProviderError,
)
from app.reliability.exceptions import InvalidResponseError
from app.reliability.reliable_llm import (
    ProviderConfigurationError,
    map_provider_error,
)


class ReliableEmbedder:
    """Normalize embedding errors and validate provider responses."""

    def __init__(self, primary: Embedder) -> None:
        if not callable(getattr(primary, "embed", None)):
            raise TypeError("Provider must implement embed")

        self.primary = primary

    def embed(self, text: str) -> EmbeddingResponse:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Embedding input must be nonempty")

        try:
            result = self.primary.embed(text)

        except (
            EmbeddingConfigurationError,
            OllamaEmbeddingConfigurationError,
        ):
            raise ProviderConfigurationError() from None

        except (
            EmbeddingProviderError,
            OllamaEmbeddingProviderError,
            URLError,
            TimeoutError,
            ConnectionError,
        ) as error:
            raise map_provider_error(error) from None

        if not isinstance(result, EmbeddingResponse):
            raise InvalidResponseError()

        if not isinstance(result.vector, list) or not result.vector:
            raise InvalidResponseError()

        if any(
            isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value)
            for value in result.vector
        ):
            raise InvalidResponseError()

        if not isinstance(result.model, str) or not result.model.strip():
            raise InvalidResponseError()

        if type(result.is_mock) is not bool:
            raise InvalidResponseError()

        return result
