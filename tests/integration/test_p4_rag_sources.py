"""Regression tests for P2/P4 source compatibility."""

from unittest.mock import Mock
from uuid import uuid4

from app.core.interfaces import LLMResponse, RetrievedChunk
from app.rag.safe_workflow import run_safe_rag_workflow


def run_workflow(monkeypatch, chunks):
    monkeypatch.setattr(
        "app.rag.safe_workflow.retrieve_relevant_chunks",
        lambda *args, **kwargs: chunks,
    )

    llm = Mock()
    llm.generate.return_value = LLMResponse(
        text="Revenue increased.",
        model="test-model",
        is_mock=True,
    )

    return run_safe_rag_workflow(
        query="What happened to revenue?",
        embedder=Mock(),
        llm=llm,
        candidates=[],
        authorized_document_ids={chunk.document_id for chunk in chunks},
        audit=Mock(),
    )


def test_highest_scoring_grounded_source(monkeypatch):
    document_id = uuid4()

    chunks = [
        RetrievedChunk(
            document_id=document_id,
            text="Revenue increased. Lower-ranked evidence.",
            score=0.5,
        ),
        RetrievedChunk(
            document_id=document_id,
            text="Revenue increased. Higher-ranked evidence.",
            score=0.9,
        ),
        RetrievedChunk(
            document_id=document_id,
            text="Expenses remained unchanged.",
            score=1.0,
        ),
    ]

    result = run_workflow(monkeypatch, chunks)

    assert len(result.sources) == 1
    assert result.sources[0].document_id == document_id
    assert result.sources[0].score == 0.9
    assert result.sources[0].chunk_text == chunks[1].text


def test_separate_grounded_documents(monkeypatch):
    first_id = uuid4()
    second_id = uuid4()

    chunks = [
        RetrievedChunk(
            document_id=first_id,
            text="Revenue increased. First document.",
            score=0.9,
        ),
        RetrievedChunk(
            document_id=second_id,
            text="Revenue increased. Second document.",
            score=0.8,
        ),
        RetrievedChunk(
            document_id=uuid4(),
            text="Expenses remained unchanged.",
            score=0.95,
        ),
    ]

    result = run_workflow(monkeypatch, chunks)

    sources = {source.document_id: source for source in result.sources}

    assert set(sources) == {first_id, second_id}
    assert sources[first_id].score == 0.9
    assert sources[second_id].score == 0.8
    assert sources[first_id].chunk_text == chunks[0].text
    assert sources[second_id].chunk_text == chunks[1].text
