"""Chooses the AI once, from the settings. The rest only knows `Embedder` and `LLMGateway`."""

import logging
from dataclasses import dataclass
from threading import Event

from app.core.config import Settings
from app.core.interfaces import Embedder, EmbeddingResponse, LLMGateway, LLMResponse
from app.core.mocks import MockEmbedder, MockLLMGateway
from app.llm.embeddings import OpenAICompatibleEmbedder
from app.llm.gateway import OpenAICompatibleLLMGateway
from app.llm.ollama_embeddings import OllamaEmbedder
from app.llm.ollama_gateway import OllamaLLMGateway
from app.reliability.exceptions import SentinelError
from app.reliability.reliable_embedder import ReliableEmbedder
from app.reliability.reliable_llm import ReliableLLMGateway
from app.services.errors import WorkError

logger = logging.getLogger("sentinel")


@dataclass(frozen=True)
class AI:
    embedder: Embedder
    llm: LLMGateway
    is_mock: bool
    # Set when the API stops, so that a long job ends at its next call instead of running on.
    stopping: Event


def make_ai(settings: Settings) -> AI:
    embedder, llm = _choose(settings)
    stopping = Event()
    return AI(
        embedder=_SafeEmbedder(ReliableEmbedder(embedder), stopping),
        llm=_SafeLLM(ReliableLLMGateway(llm), stopping),
        is_mock=isinstance(llm, MockLLMGateway),
        stopping=stopping,
    )


def _choose(settings: Settings) -> tuple[Embedder, LLMGateway]:
    if not settings.llm_model and not settings.embedding_model:
        return MockEmbedder(), MockLLMGateway()
    if not settings.llm_model or not settings.embedding_model:
        raise ValueError("Set both LLM_MODEL and EMBEDDING_MODEL, or neither for the pretend AI")
    if settings.llm_provider == "ollama":
        return OllamaEmbedder(settings), OllamaLLMGateway(settings)
    if settings.llm_provider == "openai":
        if not settings.llm_api_key:
            raise ValueError("LLM_PROVIDER=openai also needs LLM_API_KEY")
        return OpenAICompatibleEmbedder(settings), OpenAICompatibleLLMGateway(settings)
    raise ValueError("LLM_PROVIDER must be openai or ollama")


class _Safe:
    """Turns every failure of a provider into one clear error for the person who waits."""

    def __init__(self, provider, stopping: Event) -> None:
        self._provider = provider
        self._stopping = stopping

    def _call(self, method: str, text: str):
        if self._stopping.is_set():
            raise interrupted()
        try:
            return getattr(self._provider, method)(text)
        except SentinelError as exc:
            logger.warning("AI provider failed: %s", exc.error_code)
            raise WorkError(
                "AI_UNAVAILABLE",
                "The AI could not complete the request.",
                retryable=exc.retryable,
            ) from None
        except Exception as exc:
            logger.error("The AI failed: %s: %s", type(exc).__name__, exc)
            raise unavailable() from exc


class _SafeEmbedder(_Safe):
    def embed(self, text: str) -> EmbeddingResponse:
        return self._call("embed", text)


class _SafeLLM(_Safe):
    def generate(self, prompt: str) -> LLMResponse:
        return self._call("generate", prompt)


def unavailable() -> WorkError:
    return WorkError(
        "AI_UNAVAILABLE", "The AI did not answer. Try again in a moment.", retryable=True
    )


def interrupted() -> WorkError:
    return WorkError(
        "INTERRUPTED",
        "The server stopped before this was finished. Start it again.",
        retryable=True,
    )
