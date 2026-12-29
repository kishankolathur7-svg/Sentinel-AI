import json
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import Settings
from app.llm.embeddings import (
    EmbeddingConfigurationError,
    EmbeddingProviderError,
    OpenAICompatibleEmbedder,
)


def create_settings() -> Settings:
    return Settings(
        app_env="development",
        dev_auth_enabled=True,
        llm_api_key="test-key",
        embedding_model="test-embedding-model",
    )


@patch("app.llm.embeddings.urlopen")
def test_embed_returns_embedding_response(mock_urlopen):
    response_data = {
        "model": "test-embedding-model",
        "data": [{"embedding": [0.1, 0.2, 0.3]}],
    }

    mock_response = MagicMock()
    mock_response.read.return_value = json.dumps(response_data).encode()
    mock_urlopen.return_value.__enter__.return_value = mock_response

    embedder = OpenAICompatibleEmbedder(create_settings())
    result = embedder.embed("Hello Sentinel AI")

    assert result.vector == [0.1, 0.2, 0.3]
    assert result.model == "test-embedding-model"
    assert result.is_mock is False


def test_embed_rejects_empty_text():
    embedder = OpenAICompatibleEmbedder(create_settings())

    with pytest.raises(ValueError, match="Text cannot be empty"):
        embedder.embed("   ")


def test_embed_requires_api_key():
    settings = create_settings()
    settings.llm_api_key = None

    embedder = OpenAICompatibleEmbedder(settings)

    with pytest.raises(EmbeddingConfigurationError):
        embedder.embed("Hello")


def test_embed_requires_model():
    settings = create_settings()
    settings.embedding_model = None

    embedder = OpenAICompatibleEmbedder(settings)

    with pytest.raises(EmbeddingConfigurationError):
        embedder.embed("Hello")


@patch("app.llm.embeddings.urlopen")
def test_embed_rejects_invalid_provider_response(mock_urlopen):
    mock_response = MagicMock()
    mock_response.read.return_value = b'{"unexpected": "response"}'
    mock_urlopen.return_value.__enter__.return_value = mock_response

    embedder = OpenAICompatibleEmbedder(create_settings())

    with pytest.raises(EmbeddingProviderError):
        embedder.embed("Hello")
