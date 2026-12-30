import json
import ssl
from urllib.error import HTTPError, URLError

from app.core.interfaces import LLMGateway, LLMResponse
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
    SentinelError,
    ServiceUnavailableError,
)
from app.reliability.fallback import (
    FallbackResult,
    with_fallback,
)
from app.reliability.retry import RetryConfig, retry


class ProviderConfigurationError(SentinelError):
    error_code = "PROVIDER_CONFIGURATION_ERROR"
    retryable = False
    default_message = "The language model provider is not configured correctly."


class ProviderRequestError(SentinelError):
    error_code = "PROVIDER_REQUEST_FAILED"
    retryable = False
    default_message = "The language model provider could not complete the request."


TRANSIENT_HTTP_CODES = {
    408,
    429,
    500,
    502,
    503,
    504,
}


def map_provider_error(error: Exception) -> SentinelError:
    """Convert P2 provider exceptions into safe P4 exceptions."""

    if isinstance(
        error,
        (LLMConfigurationError, OllamaConfigurationError),
    ):
        return ProviderConfigurationError()

    if isinstance(error, SentinelError):
        return error

    cause = error.__cause__

    if cause is None:
        cause = error

    if isinstance(cause, HTTPError):
        if cause.code == 408:
            return OperationTimeoutError()

        if cause.code in TRANSIENT_HTTP_CODES:
            return ServiceUnavailableError()

        return ProviderRequestError()

    if isinstance(cause, TimeoutError):
        return OperationTimeoutError()

    if isinstance(cause, ssl.SSLError):
        return ProviderRequestError()

    if isinstance(cause, URLError):
        if isinstance(cause.reason, ssl.SSLError):
            return ProviderRequestError()
        if isinstance(cause.reason, TimeoutError):
            return OperationTimeoutError()

        if isinstance(
            cause.reason,
            (ConnectionError, OSError),
        ):
            return ServiceUnavailableError()

        return ProviderRequestError()

    if isinstance(cause, ConnectionError):
        return ServiceUnavailableError()

    if isinstance(
        cause,
        (
            json.JSONDecodeError,
            UnicodeDecodeError,
            KeyError,
            TypeError,
            ValueError,
        ),
    ):
        return InvalidResponseError()

    return ProviderRequestError()


class ReliableLLMGateway:
    """Add reliability controls without changing P2's gateway contract."""

    def __init__(
        self,
        primary: LLMGateway,
        fallback: LLMGateway | None = None,
        retry_config: RetryConfig | None = None,
        *,
        enable_retry: bool = False,
        enable_fallback: bool = False,
    ) -> None:
        if not callable(getattr(primary, "generate", None)):
            raise TypeError("Primary gateway must implement generate")

        if fallback is not None:
            if not callable(getattr(fallback, "generate", None)):
                raise TypeError("Fallback gateway must implement generate")

            if fallback is primary:
                raise ValueError("Primary and fallback must be different gateways")

        if type(enable_retry) is not bool:
            raise TypeError("enable_retry must be a boolean")

        if type(enable_fallback) is not bool:
            raise TypeError("enable_fallback must be a boolean")

        if enable_fallback and fallback is None:
            raise ValueError("Fallback gateway is required")

        self.primary = primary
        self.fallback = fallback
        self.retry_config = retry_config if retry_config is not None else RetryConfig()
        self.enable_retry = enable_retry
        self.enable_fallback = enable_fallback

    def _generate(
        self,
        gateway: LLMGateway,
        prompt: str,
    ) -> LLMResponse:
        try:
            response = gateway.generate(prompt)

        except (
            LLMConfigurationError,
            OllamaConfigurationError,
            LLMProviderError,
            OllamaProviderError,
            HTTPError,
            URLError,
            TimeoutError,
            ConnectionError,
        ) as error:
            raise map_provider_error(error) from None

        if not isinstance(response, LLMResponse):
            raise InvalidResponseError()

        if not isinstance(response.text, str) or not response.text.strip():
            raise InvalidResponseError()

        if not isinstance(response.model, str) or not response.model.strip():
            raise InvalidResponseError()

        if type(response.is_mock) is not bool:
            raise InvalidResponseError()

        return response

    def _generate_primary(
        self,
        prompt: str,
    ) -> LLMResponse:
        return self._generate(self.primary, prompt)

    def _generate_fallback(
        self,
        prompt: str,
    ) -> LLMResponse:
        if self.fallback is None:
            raise ProviderConfigurationError()

        return self._generate(self.fallback, prompt)

    def generate_with_metadata(
        self,
        prompt: str,
    ) -> FallbackResult[LLMResponse]:
        """Generate a response and retain fallback information."""

        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be a non-empty string")

        primary_call = retry(
            self.retry_config,
            safe_to_retry=self.enable_retry,
        )(self._generate_primary)

        if not self.enable_fallback:
            return FallbackResult(
                value=primary_call(prompt),
                used_fallback=False,
            )

        protected_call = with_fallback(
            self._generate_fallback,
            safe_to_fallback=True,
        )(primary_call)

        return protected_call(prompt)

    def generate(self, prompt: str) -> LLMResponse:
        """Preserve compatibility with the shared LLMGateway protocol."""

        return self.generate_with_metadata(prompt).value
