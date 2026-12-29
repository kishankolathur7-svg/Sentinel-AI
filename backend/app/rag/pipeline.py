"""Orchestrate query embedding and document chunk ranking."""

from app.core.interfaces import Embedder, RetrievedChunk
from app.rag.retrieval import rank_chunks


def retrieve_relevant_chunks(
    query: str,
    embedder: Embedder,
    candidates: list[tuple[RetrievedChunk, list[float]]],
    limit: int = 5,
) -> list[RetrievedChunk]:
    """Embed a query and rank the available document chunks."""

    if not query.strip():
        raise ValueError("Query cannot be empty")

    query_embedding = embedder.embed(query)

    return rank_chunks(
        query_embedding.vector,
        candidates,
        limit=limit,
    )
