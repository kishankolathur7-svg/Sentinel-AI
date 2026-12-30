"""Orchestrate query embedding and document chunk ranking."""

from app.core.interfaces import Embedder, RetrievedChunk
from app.rag.retrieval import rank_chunks


def retrieve_relevant_chunks(
    query: str,
    embedder: Embedder,
    candidates: list[tuple[RetrievedChunk, list[float]]],
    limit: int = 5,
    min_score: float = 0.0,
) -> list[RetrievedChunk]:
    """Embed a query and rank chunks above the minimum similarity score."""

    if not query.strip():
        raise ValueError("Query cannot be empty")

    query_embedding = embedder.embed(query)

    return rank_chunks(
        query_embedding.vector,
        candidates,
        limit=limit,
        min_score=min_score,
    )
