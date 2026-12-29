from uuid import uuid4

import pytest

from app.core.interfaces import RetrievedChunk
from app.core.mocks import MockEmbedder
from app.rag.pipeline import retrieve_relevant_chunks


def make_chunk(text: str) -> RetrievedChunk:
    return RetrievedChunk(
        document_id=uuid4(),
        text=text,
        score=0.0,
    )


def test_pipeline_returns_ranked_chunks():
    embedder = MockEmbedder()

    candidates = [
        (make_chunk("First document"), [1.0, 0.0, 0.0]),
        (make_chunk("Second document"), [0.0, 1.0, 0.0]),
        (make_chunk("Third document"), [0.8, 0.2, 0.0]),
    ]

    results = retrieve_relevant_chunks(
        query="Tell me about Python",
        embedder=embedder,
        candidates=candidates,
        limit=2,
    )

    assert len(results) == 2
    assert results[0].text == "First document"
    assert results[1].text == "Third document"


def test_pipeline_rejects_empty_query():
    with pytest.raises(ValueError, match="Query cannot be empty"):
        retrieve_relevant_chunks(
            query="   ",
            embedder=MockEmbedder(),
            candidates=[],
        )


def test_pipeline_returns_empty_list_when_no_candidates():
    results = retrieve_relevant_chunks(
        query="Python",
        embedder=MockEmbedder(),
        candidates=[],
    )

    assert results == []
