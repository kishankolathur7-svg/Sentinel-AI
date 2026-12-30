import json
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest

from app.core.interfaces import LLMResponse
from app.llm.gateway import (
    LLMConfigurationError,
    LLMProviderError,
)
from app.llm.ollama_gateway import (
    OllamaConfigurationError,
    OllamaProviderError,
)
from app.reliability.exceptions import (
    InvalidResponseError,
    OperationTimeoutError,
    RetryExhaustedError,
    ServiceUnavailableError,
)
from app.reliability.reliable_llm import (
    ProviderConfigurationError,
    ProviderRequestError,
    ReliableLLMGateway,
    map_provider_error,
)
from app.reliability.retry import RetryConfig


@pytest.fixture
def response():
    return LLMResponse(
        text="The company revenue increased.",
        model="test-model",
        is_mock=True,
    )


@pytest.fixture
def primary(response):
    gateway = Mock()
    gateway.generate.return_value = response
    return gateway


@pytest.fixture
def fallback(response):
    gateway = Mock()
    gateway.generate.return_value = response
    return gateway


@pytest.fixture
def retry_config():
    return RetryConfig(
        max_attempts=3,
        initial_delay=0,
        backoff_multiplier=1,
        max_delay=0,
    )


def provider_error(cause, error_type=LLMProviderError):
    error = error_type("Internal provider error")
    error.__cause__ = cause
    return error


def http_error(code):
    return HTTPError(
        url="https://example.com",
        code=code,
        msg="Provider request failed",
        hdrs=None,
        fp=None,
    )


def test_successful_generation(primary, response):
    gateway = ReliableLLMGateway(primary)

    assert gateway.generate("Question") == response

    primary.generate.assert_called_once_with("Question")


def test_successful_generation_metadata(primary, response):
    gateway = ReliableLLMGateway(primary)

    result = gateway.generate_with_metadata("Question")

    assert result.value == response
    assert result.used_fallback is False
    assert result.primary_error_code is None


@pytest.mark.parametrize(
    "prompt",
    ["", " ", "\n", None, 123],
)
def test_invalid_prompt(primary, prompt):
    gateway = ReliableLLMGateway(primary)

    with pytest.raises(ValueError):
        gateway.generate(prompt)

    primary.generate.assert_not_called()


@pytest.mark.parametrize(
    "code",
    [429, 500, 502, 503, 504],
)
def test_transient_http_error(code):
    error = provider_error(http_error(code))

    result = map_provider_error(error)

    assert isinstance(result, ServiceUnavailableError)
    assert result.retryable is True


@pytest.mark.parametrize(
    "code",
    [400, 401, 403, 404, 422],
)
def test_permanent_http_error(code):
    error = provider_error(http_error(code))

    result = map_provider_error(error)

    assert isinstance(result, ProviderRequestError)
    assert result.retryable is False


def test_http_timeout():
    result = map_provider_error(provider_error(http_error(408)))

    assert isinstance(result, OperationTimeoutError)


def test_direct_timeout():
    result = map_provider_error(TimeoutError())

    assert isinstance(result, OperationTimeoutError)


def test_wrapped_timeout():
    result = map_provider_error(provider_error(TimeoutError()))

    assert isinstance(result, OperationTimeoutError)


def test_url_timeout():
    result = map_provider_error(provider_error(URLError(TimeoutError())))

    assert isinstance(result, OperationTimeoutError)


def test_connection_failure():
    result = map_provider_error(provider_error(URLError(ConnectionRefusedError())))

    assert isinstance(result, ServiceUnavailableError)


def test_invalid_json():
    result = map_provider_error(
        provider_error(
            json.JSONDecodeError(
                "Invalid JSON",
                "",
                0,
            )
        )
    )

    assert isinstance(result, InvalidResponseError)


@pytest.mark.parametrize(
    "cause",
    [ValueError(), KeyError(), TypeError()],
)
def test_invalid_provider_response(cause):
    result = map_provider_error(provider_error(cause))

    assert isinstance(result, InvalidResponseError)


@pytest.mark.parametrize(
    "error_type",
    [
        LLMConfigurationError,
        OllamaConfigurationError,
    ],
)
def test_configuration_error(error_type):
    result = map_provider_error(error_type("Invalid configuration"))

    assert isinstance(result, ProviderConfigurationError)
    assert result.retryable is False


def test_ollama_provider_error():
    error = provider_error(
        http_error(503),
        OllamaProviderError,
    )

    assert isinstance(
        map_provider_error(error),
        ServiceUnavailableError,
    )


def test_unknown_provider_error():
    result = map_provider_error(LLMProviderError("Unknown error"))

    assert isinstance(result, ProviderRequestError)


def test_retry_disabled_by_default(primary, retry_config):
    primary.generate.side_effect = provider_error(http_error(503))

    gateway = ReliableLLMGateway(
        primary,
        retry_config=retry_config,
    )

    with pytest.raises(ServiceUnavailableError):
        gateway.generate("Question")

    assert primary.generate.call_count == 1


def test_retry_then_success(
    primary,
    response,
    retry_config,
):
    primary.generate.side_effect = [
        provider_error(http_error(503)),
        provider_error(http_error(429)),
        response,
    ]

    gateway = ReliableLLMGateway(
        primary,
        retry_config=retry_config,
        enable_retry=True,
    )

    assert gateway.generate("Question") == response
    assert primary.generate.call_count == 3


def test_retry_exhausted(primary, retry_config):
    primary.generate.side_effect = provider_error(http_error(503))

    gateway = ReliableLLMGateway(
        primary,
        retry_config=retry_config,
        enable_retry=True,
    )

    with pytest.raises(RetryExhaustedError):
        gateway.generate("Question")

    assert primary.generate.call_count == 3


def test_no_retry_for_authentication_error(
    primary,
    retry_config,
):
    primary.generate.side_effect = provider_error(http_error(401))

    gateway = ReliableLLMGateway(
        primary,
        retry_config=retry_config,
        enable_retry=True,
    )

    with pytest.raises(ProviderRequestError):
        gateway.generate("Question")

    assert primary.generate.call_count == 1


def test_no_retry_for_configuration_error(
    primary,
    retry_config,
):
    primary.generate.side_effect = LLMConfigurationError("Missing configuration")

    gateway = ReliableLLMGateway(
        primary,
        retry_config=retry_config,
        enable_retry=True,
    )

    with pytest.raises(ProviderConfigurationError):
        gateway.generate("Question")

    assert primary.generate.call_count == 1


def test_fallback_after_retry_exhaustion(
    primary,
    fallback,
    response,
    retry_config,
):
    primary.generate.side_effect = provider_error(http_error(503))

    gateway = ReliableLLMGateway(
        primary,
        fallback,
        retry_config,
        enable_retry=True,
        enable_fallback=True,
    )

    result = gateway.generate_with_metadata("Question")

    assert result.value == response
    assert result.used_fallback is True
    assert result.primary_error_code == "RETRY_EXHAUSTED"

    assert primary.generate.call_count == 3
    fallback.generate.assert_called_once_with("Question")


def test_fallback_after_timeout(primary, fallback, response):
    primary.generate.side_effect = provider_error(TimeoutError())

    gateway = ReliableLLMGateway(
        primary,
        fallback,
        enable_fallback=True,
    )

    result = gateway.generate_with_metadata("Question")

    assert result.value == response
    assert result.used_fallback is True
    assert result.primary_error_code == "OPERATION_TIMEOUT"


def test_fallback_disabled_by_default(primary, fallback):
    primary.generate.side_effect = provider_error(http_error(503))

    gateway = ReliableLLMGateway(primary, fallback)

    with pytest.raises(ServiceUnavailableError):
        gateway.generate("Question")

    fallback.generate.assert_not_called()


def test_no_fallback_after_primary_success(
    primary,
    fallback,
    response,
):
    gateway = ReliableLLMGateway(
        primary,
        fallback,
        enable_fallback=True,
    )

    assert gateway.generate("Question") == response

    fallback.generate.assert_not_called()


def test_no_fallback_for_permanent_error(primary, fallback):
    primary.generate.side_effect = provider_error(http_error(401))

    gateway = ReliableLLMGateway(
        primary,
        fallback,
        enable_fallback=True,
    )

    with pytest.raises(ProviderRequestError):
        gateway.generate("Question")

    fallback.generate.assert_not_called()


def test_fallback_failure(primary, fallback):
    primary.generate.side_effect = provider_error(http_error(503))

    fallback.generate.side_effect = provider_error(
        http_error(503),
        OllamaProviderError,
    )

    gateway = ReliableLLMGateway(
        primary,
        fallback,
        enable_fallback=True,
    )

    with pytest.raises(ServiceUnavailableError):
        gateway.generate("Question")

    fallback.generate.assert_called_once_with("Question")


@pytest.mark.parametrize(
    "invalid_response",
    [None, {}, "answer", 123],
)
def test_invalid_response_type(primary, invalid_response):
    primary.generate.return_value = invalid_response

    gateway = ReliableLLMGateway(primary)

    with pytest.raises(InvalidResponseError):
        gateway.generate("Question")


@pytest.mark.parametrize(
    "update",
    [
        {"text": ""},
        {"text": " "},
        {"text": None},
        {"model": ""},
        {"model": " "},
        {"is_mock": "yes"},
    ],
)
def test_invalid_response_fields(primary, response, update):
    primary.generate.return_value = response.model_copy(update=update)

    gateway = ReliableLLMGateway(primary)

    with pytest.raises(InvalidResponseError):
        gateway.generate("Question")


def test_invalid_response_does_not_trigger_fallback(
    primary,
    fallback,
):
    primary.generate.return_value = None

    gateway = ReliableLLMGateway(
        primary,
        fallback,
        enable_retry=True,
        enable_fallback=True,
    )

    with pytest.raises(InvalidResponseError):
        gateway.generate("Question")

    assert primary.generate.call_count == 1
    fallback.generate.assert_not_called()


def test_missing_fallback(primary):
    with pytest.raises(ValueError):
        ReliableLLMGateway(
            primary,
            enable_fallback=True,
        )


def test_same_primary_and_fallback(primary):
    with pytest.raises(ValueError):
        ReliableLLMGateway(
            primary,
            primary,
        )


def test_invalid_primary():
    with pytest.raises(TypeError):
        ReliableLLMGateway(None)


def test_invalid_fallback(primary):
    with pytest.raises(TypeError):
        ReliableLLMGateway(
            primary,
            fallback=123,
        )


def test_safe_error_message(primary):
    private_message = "Private provider diagnostic information"

    primary.generate.side_effect = LLMProviderError(private_message)

    gateway = ReliableLLMGateway(primary)

    with pytest.raises(ProviderRequestError) as error:
        gateway.generate("Question")

    assert private_message not in str(error.value)
    assert private_message not in str(error.value.to_dict())
