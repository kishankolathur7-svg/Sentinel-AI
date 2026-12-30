import pytest

from app.core.config import Settings
from app.core.mocks import MockLLMGateway
from app.llm.embeddings import OpenAICompatibleEmbedder
from app.llm.gateway import OpenAICompatibleLLMGateway
from app.llm.ollama_embeddings import OllamaEmbedder
from app.llm.ollama_gateway import OllamaLLMGateway
from app.reliability.reliable_embedder import ReliableEmbedder
from app.reliability.reliable_llm import ReliableLLMGateway
from app.services.ai import make_ai

MODELS = {"llm_model": "a", "embedding_model": "b"}


def choose(**values):
    return make_ai(Settings(_env_file=None, app_env="development", dev_auth_enabled=True, **values))


def test_without_a_model_the_ai_is_pretended():
    ai = choose()
    assert ai.is_mock
    assert isinstance(ai.llm._provider, ReliableLLMGateway)
    assert isinstance(ai.llm._provider.primary, MockLLMGateway)


@pytest.mark.parametrize(
    ("values", "llm", "embedder"),
    [
        ({"llm_provider": "ollama"}, OllamaLLMGateway, OllamaEmbedder),
        (
            {"llm_provider": "openai", "llm_api_key": "k"},
            OpenAICompatibleLLMGateway,
            OpenAICompatibleEmbedder,
        ),
    ],
)
def test_the_settings_choose_the_provider(values, llm, embedder):
    ai = choose(**MODELS, **values)
    assert not ai.is_mock
    assert isinstance(ai.llm._provider, ReliableLLMGateway)
    assert isinstance(ai.embedder._provider, ReliableEmbedder)
    assert isinstance(ai.llm._provider.primary, llm)
    assert isinstance(ai.embedder._provider.primary, embedder)


@pytest.mark.parametrize(
    "values",
    [{"llm_model": "a"}, {"embedding_model": "b"}, MODELS, MODELS | {"llm_provider": "x"}],
)
def test_half_finished_settings_stop_the_api_at_the_start(values):
    with pytest.raises(ValueError, match="LLM_"):
        choose(**values)
