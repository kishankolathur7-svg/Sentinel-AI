"""Orchestrate retrieval and answering for a RAG workflow."""

from app.core.interfaces import Embedder, LLMGateway, RetrievedChunk
from app.rag.answering import answer_with_context
from app.rag.pipeline import retrieve_relevant_chunks
from app.rag.results import RAGResult, RAGSource


def run_rag_workflow(
    query: str,
    embedder: Embedder,
    llm: LLMGateway,
    candidates: list[tuple[RetrievedChunk, list[float]]],
    limit: int = 5,
    min_score: float = 0.0,
) -> RAGResult:
    """Retrieve relevant chunks and generate an answer with source references."""

    if not query.strip():
        raise ValueError("Query cannot be empty")

    chunks = retrieve_relevant_chunks(
        query=query,
        embedder=embedder,
        candidates=candidates,
        limit=limit,
        min_score=min_score,
    )

    if not chunks:
        raise ValueError("No relevant document context was found")

    answer = answer_with_context(
        query=query,
        chunks=chunks,
        llm=llm,
    )

    # Keep the highest-scoring chunk for each document.
    source_scores: dict = {}

    for chunk in chunks:
        current = source_scores.get(chunk.document_id)

        if current is None or chunk.score > current.score:
            source_scores[chunk.document_id] = chunk

    sources = [
        RAGSource(
            document_id=chunk.document_id,
            score=chunk.score,
            chunk_text=chunk.text,
        )
        for chunk in source_scores.values()
    ]

    return RAGResult(
        answer=answer,
        sources=sources,
    )
