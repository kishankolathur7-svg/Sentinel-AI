from uuid import uuid4

import pytest

from app.core.interfaces import RetrievedChunk
from app.rag.retrieval import rank_chunks


def make_chunk(text: str) -> RetrievedChunk:
    return RetrievedChunk(
        document_id=uuid4(),
        text=text,
        score=0.0,
    )


def test_rank_chunks_orders_by_similarity():
    query_vector = [1.0, 0.0, 0.0]

    candidates = [
        (make_chunk("Unrelated content"), [0.0, 1.0, 0.0]),
        (make_chunk("Highly relevant content"), [0.9, 0.1, 0.0]),
        (make_chunk("Somewhat relevant content"), [0.7, 0.3, 0.0]),
    ]

    results = rank_chunks(query_vector, candidates)

    assert len(results) == 2
    assert results[0].text == "Highly relevant content"
    assert results[1].text == "Somewhat relevant content"


def test_rank_chunks_excludes_zero_similarity_chunks():
    query_vector = [1.0, 0.0, 0.0]

    candidates = [
        (make_chunk("Relevant"), [1.0, 0.0, 0.0]),
        (make_chunk("Unrelated"), [0.0, 1.0, 0.0]),
    ]

    results = rank_chunks(query_vector, candidates)

    assert len(results) == 1
    assert results[0].text == "Relevant"


def test_rank_chunks_respects_limit():
    query_vector = [1.0, 0.0, 0.0]

    candidates = [
        (make_chunk("First"), [1.0, 0.0, 0.0]),
        (make_chunk("Second"), [0.8, 0.2, 0.0]),
        (make_chunk("Third"), [0.6, 0.4, 0.0]),
    ]

    results = rank_chunks(query_vector, candidates, limit=2)

    assert len(results) == 2


def test_rank_chunks_rejects_non_positive_limit():
    with pytest.raises(ValueError, match="Limit must be positive"):
        rank_chunks([1.0, 0.0], [], limit=0)


def test_rank_chunks_rejects_different_vector_dimensions():
    candidates = [
        (make_chunk("Example"), [1.0, 0.0]),
    ]

    with pytest.raises(ValueError, match="same dimensions"):
        rank_chunks([1.0, 0.0, 0.0], candidates)


def test_rank_chunks_rejects_zero_vectors():
    candidates = [
        (make_chunk("Example"), [0.0, 0.0, 0.0]),
    ]

    with pytest.raises(ValueError, match="Zero vectors"):
        rank_chunks([1.0, 0.0, 0.0], candidates)


def test_rank_chunks_applies_similarity_threshold():
    candidates = [
        (make_chunk("Strong match"), [0.95, 0.0, 0.0]),
        (make_chunk("Weak match"), [0.5, 0.866, 0.0]),
    ]

    results = rank_chunks(
        [1.0, 0.0, 0.0],
        candidates,
        min_score=0.7,
    )

    assert len(results) == 1
    assert results[0].text == "Strong match"


def test_rank_chunks_accepts_score_equal_to_threshold():
    candidates = [
        (make_chunk("Matching chunk"), [0.8, 0.6, 0.0]),
    ]

    results = rank_chunks(
        [1.0, 0.0, 0.0],
        candidates,
        min_score=0.8,
    )

    assert len(results) == 1


def test_rank_chunks_rejects_invalid_similarity_threshold():
    with pytest.raises(
        ValueError,
        match="Minimum similarity score must be between 0 and 1",
    ):
        rank_chunks(
            [1.0, 0.0],
            [],
            min_score=1.5,
        )
