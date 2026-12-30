from uuid import uuid4

import pytest

from app.core.interfaces import LLMResponse, RetrievedChunk
from app.rag.answering import answer_with_context


class FakeLLM:
    """A fake language model for testing."""

    def __init__(self, response_text="Python is a programming language."):
        self.received_prompt = ""
        self.response_text = response_text

    def generate(self, prompt: str) -> LLMResponse:
        self.received_prompt = prompt

        return LLMResponse(
            text=self.response_text,
            model="fake-model",
            is_mock=True,
        )


def make_chunk(text: str) -> RetrievedChunk:
    return RetrievedChunk(
        document_id=uuid4(),
        text=text,
        score=0.95,
    )


def test_answer_with_context_returns_llm_response():
    llm = FakeLLM()
    chunks = [make_chunk("Python is a programming language.")]

    result = answer_with_context(
        query="What is Python?",
        chunks=chunks,
        llm=llm,
    )

    assert result.text == "Python is a programming language."
    assert result.model == "fake-model"
    assert result.is_mock is True


def test_answer_with_context_sends_question_to_llm():
    llm = FakeLLM()

    answer_with_context(
        query="What is Python?",
        chunks=[make_chunk("Python is a programming language.")],
        llm=llm,
    )

    assert "What is Python?" in llm.received_prompt


def test_answer_with_context_sends_document_context_to_llm():
    llm = FakeLLM()

    answer_with_context(
        query="Explain Python.",
        chunks=[make_chunk("Python is used in AI.")],
        llm=llm,
    )

    assert "Python is used in AI." in llm.received_prompt


def test_answer_with_context_rejects_empty_query():
    with pytest.raises(ValueError, match="Query cannot be empty"):
        answer_with_context(
            query="   ",
            chunks=[make_chunk("Python is used in AI.")],
            llm=FakeLLM(),
        )


def test_answer_with_context_rejects_empty_chunks():
    with pytest.raises(ValueError, match="At least one context chunk is required"):
        answer_with_context(
            query="Explain Python.",
            chunks=[],
            llm=FakeLLM(),
        )


def test_answer_with_context_rejects_whitespace_only_context():
    with pytest.raises(ValueError, match="Retrieved context cannot be empty"):
        answer_with_context(
            query="Explain Python.",
            chunks=[make_chunk("   ")],
            llm=FakeLLM(),
        )


def test_answer_with_context_rejects_empty_llm_response():
    with pytest.raises(ValueError, match="LLM returned an empty answer"):
        answer_with_context(
            query="Explain Python.",
            chunks=[make_chunk("Python is used in AI.")],
            llm=FakeLLM(response_text="   "),
        )
