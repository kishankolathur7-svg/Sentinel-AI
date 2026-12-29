"""Ollama local language model gateway."""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.core.config import Settings
from app.core.interfaces import LLMGateway, LLMResponse


class OllamaConfigurationError(RuntimeError):
    """Raised when Ollama configuration is invalid."""


class OllamaProviderError(RuntimeError):
    """Raised when the Ollama request fails."""


class OllamaLLMGateway(LLMGateway):
    """Generate responses using a locally running Ollama model."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, prompt: str) -> LLMResponse:
        """Generate a response using the configured Ollama model."""

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        if not self.settings.llm_model:
            raise OllamaConfigurationError("LLM_MODEL is not configured")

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
            raise OllamaConfigurationError("OLLAMA_BASE_URL must be a valid HTTP or HTTPS URL")

        url = base_url + "/api/chat"

        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "stream": False,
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
            raise OllamaProviderError(f"Ollama returned HTTP {exc.code}") from exc

        except (URLError, TimeoutError) as exc:
            raise OllamaProviderError(
                "Could not connect to Ollama. Check that Ollama is running."
            ) from exc

        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise OllamaProviderError("Ollama returned invalid JSON") from exc

        try:
            if not isinstance(result, dict):
                raise ValueError("Response must be an object")

            message = result["message"]

            if not isinstance(message, dict):
                raise ValueError("Message must be an object")

            generated_text = message["content"]
            model = result.get("model", self.settings.llm_model)

            if not isinstance(generated_text, str) or not generated_text.strip():
                raise ValueError("No generated text found")

            if not isinstance(model, str) or not model.strip():
                raise ValueError("Invalid model name")

        except (KeyError, TypeError, ValueError) as exc:
            raise OllamaProviderError("Ollama returned an unexpected response") from exc

        return LLMResponse(
            text=generated_text,
            model=model,
            is_mock=False,
        )
