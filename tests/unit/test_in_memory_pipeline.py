from uuid import uuid4

import pytest

from app.core.interfaces import EmbeddingResponse, LLMResponse
from app.rag.in_memory_pipeline import InMemoryRAGPipeline
from app.schemas.document import ContentType


class FakeEmbedder:
    """Return predictable vectors for testing."""

    def embed(self, text: str) -> EmbeddingResponse:
        if "Python" in text or "programming" in text:
            vector = [1.0, 0.0, 0.0]
        else:
            vector = [0.0, 1.0, 0.0]

        return EmbeddingResponse(
            vector=vector,
            model="fake-model",
            is_mock=True,
        )


class FakeLLM:
    """Return a predictable answer for testing."""

    def generate(self, prompt: str) -> LLMResponse:
        return LLMResponse(
            text="Python is a programming language.",
            model="fake-llm",
            is_mock=True,
        )


def make_pipeline() -> InMemoryRAGPipeline:
    return InMemoryRAGPipeline(
        embedder=FakeEmbedder(),
        llm=FakeLLM(),
    )


def test_add_document_processes_text():
    pipeline = make_pipeline()
    document_id = uuid4()

    count = pipeline.add_document(
        document_id=document_id,
        content=b"Python is a programming language.",
        content_type=ContentType.TXT,
    )

    assert count == 1
    assert len(pipeline.candidates) == 1
    assert pipeline.candidates[0][0].document_id == document_id


def test_answer_returns_answer_and_sources():
    pipeline = make_pipeline()
    document_id = uuid4()

    pipeline.add_document(
        document_id=document_id,
        content=b"Python is a programming language.",
        content_type=ContentType.TXT,
    )

    result = pipeline.answer("What is Python?")

    assert result.answer.text == "Python is a programming language."
    assert result.answer.is_mock is True
    assert len(result.sources) == 1
    assert result.sources[0].document_id == document_id


def test_add_document_handles_empty_text():
    pipeline = make_pipeline()

    count = pipeline.add_document(
        document_id=uuid4(),
        content=b"",
        content_type=ContentType.TXT,
    )

    assert count == 0
    assert pipeline.candidates == []


def test_answer_rejects_empty_query():
    pipeline = make_pipeline()

    with pytest.raises(ValueError, match="Query cannot be empty"):
        pipeline.answer("")


def test_answer_rejects_documents_without_relevant_chunks():
    pipeline = make_pipeline()

    with pytest.raises(ValueError, match="No relevant document context"):
        pipeline.answer("What is Python?")
