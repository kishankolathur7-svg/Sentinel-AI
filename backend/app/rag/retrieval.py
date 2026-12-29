"""Utilities for ranking document chunks by semantic similarity."""

from app.core.interfaces import RetrievedChunk
from app.rag.vector_basics import calculate_cosine_similarity


def rank_chunks(
    query_vector: list[float],
    candidates: list[tuple[RetrievedChunk, list[float]]],
    limit: int = 5,
) -> list[RetrievedChunk]:
    """Return the most similar chunks, ordered from highest to lowest score."""

    if limit <= 0:
        raise ValueError("Limit must be positive")

    scored_chunks: list[RetrievedChunk] = []

    for chunk, chunk_vector in candidates:
        score = calculate_cosine_similarity(query_vector, chunk_vector)

        # Ignore chunks with zero or negative similarity.
        if score <= 0:
            continue

        scored_chunks.append(
            RetrievedChunk(
                document_id=chunk.document_id,
                text=chunk.text,
                score=score,
            )
        )

    scored_chunks.sort(
        key=lambda chunk: chunk.score,
        reverse=True,
    )

    return scored_chunks[:limit]
