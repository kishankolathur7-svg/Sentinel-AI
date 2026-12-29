"""Tests for the OpenAI Responses API gateway."""

import json
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

from app.core.interfaces import LLMResponse
from app.llm.gateway import (
    LLMConfigurationError,
    LLMProviderError,
    OpenAICompatibleLLMGateway,
)


def make_settings(**overrides):
    """Create test settings without using a real API key."""

    values = {
        "llm_api_key": "test-api-key",
        "llm_model": "test-model",
        "llm_api_base_url": "https://api.test.com/v1",
        "llm_timeout_seconds": 30,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class FakeHTTPResponse:
    """Simulate a successful HTTP response."""

    def __init__(self, data):
        self.data = json.dumps(data).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return self.data


def test_generate_returns_llm_response(monkeypatch):
    """Test request format and Responses API output parsing."""

    def fake_urlopen(request, timeout):
        assert isinstance(request, Request)
        assert request.full_url == "https://api.test.com/v1/responses"
        assert timeout == 30
        assert request.get_header("Authorization") == "Bearer test-api-key"

        payload = json.loads(request.data.decode("utf-8"))

        assert payload["model"] == "test-model"
        assert payload["input"] == "Say hello"

        return FakeHTTPResponse(
            {
                "id": "resp_test123",
                "object": "response",
                "model": "test-model",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "Hello from the AI",
                            }
                        ],
                    }
                ],
            }
        )

    monkeypatch.setattr("app.llm.gateway.urlopen", fake_urlopen)

    gateway = OpenAICompatibleLLMGateway(make_settings())
    result = gateway.generate("Say hello")

    assert isinstance(result, LLMResponse)
    assert result.text == "Hello from the AI"
    assert result.model == "test-model"
    assert result.is_mock is False


def test_generate_rejects_empty_prompt():
    gateway = OpenAICompatibleLLMGateway(make_settings())

    with pytest.raises(ValueError, match="Prompt cannot be empty"):
        gateway.generate("   ")


def test_generate_requires_api_key():
    gateway = OpenAICompatibleLLMGateway(make_settings(llm_api_key=None))

    with pytest.raises(LLMConfigurationError, match="LLM_API_KEY"):
        gateway.generate("Hello")


def test_generate_requires_model():
    gateway = OpenAICompatibleLLMGateway(make_settings(llm_model=None))

    with pytest.raises(LLMConfigurationError, match="LLM_MODEL"):
        gateway.generate("Hello")


@pytest.mark.parametrize(
    "url",
    [
        "http://api.test.com/v1",
        "file:///tmp/test",
        "invalid-url",
    ],
)
def test_generate_rejects_unsafe_url(url):
    gateway = OpenAICompatibleLLMGateway(make_settings(llm_api_base_url=url))

    with pytest.raises(LLMConfigurationError, match="HTTPS"):
        gateway.generate("Hello")


def test_generate_handles_connection_error(monkeypatch):
    def fake_urlopen(request, timeout):
        raise URLError("Connection failed")

    monkeypatch.setattr("app.llm.gateway.urlopen", fake_urlopen)

    gateway = OpenAICompatibleLLMGateway(make_settings())

    with pytest.raises(LLMProviderError, match="Could not connect"):
        gateway.generate("Hello")


def test_generate_handles_invalid_json(monkeypatch):
    class InvalidJSONResponse(FakeHTTPResponse):
        def __init__(self):
            self.data = b"not valid json"

    def fake_urlopen(request, timeout):
        return InvalidJSONResponse()

    monkeypatch.setattr("app.llm.gateway.urlopen", fake_urlopen)

    gateway = OpenAICompatibleLLMGateway(make_settings())

    with pytest.raises(LLMProviderError, match="invalid JSON"):
        gateway.generate("Hello")


def test_generate_handles_provider_http_error(monkeypatch):
    def fake_urlopen(request, timeout):
        raise HTTPError(
            url=request.full_url,
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=None,
        )

    monkeypatch.setattr("app.llm.gateway.urlopen", fake_urlopen)

    gateway = OpenAICompatibleLLMGateway(make_settings())

    with pytest.raises(
        LLMProviderError,
        match="HTTP 400",
    ):
        gateway.generate("Hello")


def test_generate_rejects_unexpected_response(monkeypatch):
    def fake_urlopen(request, timeout):
        return FakeHTTPResponse(
            {
                "model": "test-model",
                "output": [],
            }
        )

    monkeypatch.setattr("app.llm.gateway.urlopen", fake_urlopen)

    gateway = OpenAICompatibleLLMGateway(make_settings())

    with pytest.raises(
        LLMProviderError,
        match="unexpected response",
    ):
        gateway.generate("Hello")
