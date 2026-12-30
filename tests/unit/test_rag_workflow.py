from uuid import uuid4

import pytest

from app.core.interfaces import EmbeddingResponse, LLMResponse, RetrievedChunk
from app.rag.results import RAGResult
from app.rag.workflow import run_rag_workflow


class FakeEmbedder:
    """Return a predictable query vector."""

    def embed(self, text: str) -> EmbeddingResponse:
        return EmbeddingResponse(
            vector=[1.0, 0.0, 0.0],
            model="fake-embedding-model",
            is_mock=True,
        )


class FakeLLM:
    """Return a predictable answer and capture the prompt."""

    def __init__(self):
        self.received_prompt = ""

    def generate(self, prompt: str) -> LLMResponse:
        self.received_prompt = prompt

        return LLMResponse(
            text="Python is a programming language.",
            model="fake-llm",
            is_mock=True,
        )


def make_chunk(
    text: str,
    document_id=None,
) -> RetrievedChunk:
    return RetrievedChunk(
        document_id=document_id or uuid4(),
        text=text,
        score=0.0,
    )


def test_workflow_returns_answer_and_sources():
    embedder = FakeEmbedder()
    llm = FakeLLM()

    document_id = uuid4()

    candidates = [
        (
            make_chunk("Python is a programming language.", document_id),
            [1.0, 0.0, 0.0],
        ),
        (
            make_chunk("The weather is sunny."),
            [0.0, 1.0, 0.0],
        ),
    ]

    result = run_rag_workflow(
        query="What is Python?",
        embedder=embedder,
        llm=llm,
        candidates=candidates,
    )

    assert isinstance(result, RAGResult)
    assert result.answer.text == "Python is a programming language."
    assert result.answer.is_mock is True
    assert len(result.sources) == 1
    assert result.sources[0].document_id == document_id
    assert result.sources[0].score > 0
    assert result.sources[0].chunk_text == "Python is a programming language."
    assert "Python is a programming language." in llm.received_prompt
    assert "What is Python?" in llm.received_prompt


def test_workflow_rejects_empty_query():
    with pytest.raises(ValueError, match="Query cannot be empty"):
        run_rag_workflow(
            query="   ",
            embedder=FakeEmbedder(),
            llm=FakeLLM(),
            candidates=[],
        )


def test_workflow_rejects_empty_candidates():
    with pytest.raises(
        ValueError,
        match="No relevant document context was found",
    ):
        run_rag_workflow(
            query="What is Python?",
            embedder=FakeEmbedder(),
            llm=FakeLLM(),
            candidates=[],
        )


def test_workflow_respects_result_limit():
    embedder = FakeEmbedder()
    llm = FakeLLM()

    candidates = [
        (make_chunk("First document."), [1.0, 0.0, 0.0]),
        (make_chunk("Second document."), [0.8, 0.2, 0.0]),
        (make_chunk("Third document."), [0.6, 0.4, 0.0]),
    ]

    run_rag_workflow(
        query="Explain Python.",
        embedder=embedder,
        llm=llm,
        candidates=candidates,
        limit=1,
    )

    assert "First document." in llm.received_prompt
    assert "Second document." not in llm.received_prompt
    assert "Third document." not in llm.received_prompt
