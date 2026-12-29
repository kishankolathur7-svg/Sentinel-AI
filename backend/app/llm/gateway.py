"""OpenAI Responses API language model gateway."""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.core.config import Settings
from app.core.interfaces import LLMGateway, LLMResponse


class LLMConfigurationError(RuntimeError):
    """Raised when LLM configuration is missing or invalid."""


class LLMProviderError(RuntimeError):
    """Raised when the LLM provider request fails."""


class OpenAICompatibleLLMGateway(LLMGateway):
    """Send prompts to the OpenAI Responses API."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, prompt: str) -> LLMResponse:
        """Generate a response from the configured language model."""

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        if not self.settings.llm_api_key:
            raise LLMConfigurationError("LLM_API_KEY is not configured")

        if not self.settings.llm_model:
            raise LLMConfigurationError("LLM_MODEL is not configured")

        base_url = self.settings.llm_api_base_url.rstrip("/")
        parsed_url = urlparse(base_url)

        if parsed_url.scheme != "https" or not parsed_url.netloc:
            raise LLMConfigurationError("LLM API base URL must be a valid HTTPS URL")

        url = base_url + "/responses"

        payload = {
            "model": self.settings.llm_model,
            "input": prompt,
        }

        request = Request(  # noqa: S310
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": (f"Bearer {self.settings.llm_api_key}"),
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
            try:
                error_body = exc.read().decode("utf-8")
                error_data = json.loads(error_body)

                error = error_data.get("error", {})

                if isinstance(error, dict):
                    message = error.get(
                        "message",
                        "No detailed error message provided",
                    )
                else:
                    message = "Invalid provider error response"

                if not isinstance(message, str):
                    message = "Invalid provider error message"

                # Never expose the configured API key in an error.
                message = message.replace(
                    self.settings.llm_api_key,
                    "[REDACTED]",
                )

            except (json.JSONDecodeError, UnicodeDecodeError):
                message = "Could not read provider error details"

            finally:
                exc.close()

            raise LLMProviderError(f"LLM provider returned HTTP {exc.code}: {message}") from exc

        except (URLError, TimeoutError) as exc:
            raise LLMProviderError("Could not connect to the LLM provider") from exc

        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise LLMProviderError("LLM provider returned invalid JSON") from exc

        try:
            if not isinstance(result, dict):
                raise ValueError("Response must be an object")

            output_items = result["output"]

            if not isinstance(output_items, list):
                raise ValueError("Output must be a list")

            text_parts: list[str] = []

            for item in output_items:
                if not isinstance(item, dict):
                    continue

                if item.get("type") != "message":
                    continue

                content_items = item.get("content", [])

                if not isinstance(content_items, list):
                    continue

                for content in content_items:
                    if not isinstance(content, dict):
                        continue

                    if content.get("type") == "output_text":
                        text = content.get("text")

                        if isinstance(text, str) and text.strip():
                            text_parts.append(text)

            generated_text = "\n".join(text_parts)

            model = result.get(
                "model",
                self.settings.llm_model,
            )

            if not generated_text:
                raise ValueError("No output text found")

            if not isinstance(model, str) or not model.strip():
                raise ValueError("Invalid model name")

        except (KeyError, TypeError, ValueError) as exc:
            raise LLMProviderError("LLM provider returned an unexpected response") from exc

        return LLMResponse(
            text=generated_text,
            model=model,
            is_mock=False,
        )
