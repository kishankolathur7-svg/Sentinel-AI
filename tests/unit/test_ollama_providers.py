import json
from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.llm.ollama_embeddings import OllamaEmbedder
from app.llm.ollama_gateway import OllamaLLMGateway


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        app_env="development",
        dev_auth_enabled=True,
        llm_model="qwen3:4b",
        embedding_model="nomic-embed-text",
        ollama_base_url="http://localhost:11434",
        llm_timeout_seconds=30,
    )


def mock_response(monkeypatch, module, response_data):
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(response_data).encode("utf-8")

    monkeypatch.setattr(
        module,
        "urlopen",
        lambda *args, **kwargs: response,
    )

    return response


def test_ollama_gateway_success(monkeypatch, settings):
    import app.llm.ollama_gateway as module

    mock_response(
        monkeypatch,
        module,
        {
            "model": "qwen3:4b",
            "message": {
                "role": "assistant",
                "content": "Sentinel AI is working.",
            },
        },
    )

    result = OllamaLLMGateway(settings).generate("Hello")

    assert result.text == "Sentinel AI is working."
    assert result.model == "qwen3:4b"
    assert result.is_mock is False


def test_ollama_gateway_rejects_empty_prompt(settings):
    with pytest.raises(ValueError, match="Prompt cannot be empty"):
        OllamaLLMGateway(settings).generate("   ")


def test_ollama_embedder_success(monkeypatch, settings):
    import app.llm.ollama_embeddings as module

    vector = [0.1, 0.2, 0.3]

    mock_response(
        monkeypatch,
        module,
        {"embedding": vector},
    )

    result = OllamaEmbedder(settings).embed("Sentinel AI")

    assert result.vector == vector
    assert result.model == "nomic-embed-text"
    assert result.is_mock is False


def test_ollama_embedder_rejects_empty_text(settings):
    with pytest.raises(ValueError, match="Text cannot be empty"):
        OllamaEmbedder(settings).embed("   ")


def test_ollama_embedder_rejects_invalid_vector(
    monkeypatch,
    settings,
):
    import app.llm.ollama_embeddings as module

    mock_response(
        monkeypatch,
        module,
        {"embedding": [0.1, float("nan")]},
    )

    with pytest.raises(
        RuntimeError,
        match="unexpected embedding response",
    ):
        OllamaEmbedder(settings).embed("Sentinel AI")
