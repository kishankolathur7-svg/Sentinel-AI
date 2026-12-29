"""Orchestrate retrieval and answering for a RAG workflow."""

from app.core.interfaces import (
    Embedder,
    LLMGateway,
    RetrievedChunk,
)
from app.rag.answering import answer_with_context
from app.rag.pipeline import retrieve_relevant_chunks
from app.rag.results import RAGResult, RAGSource


def run_rag_workflow(
    query: str,
    embedder: Embedder,
    llm: LLMGateway,
    candidates: list[tuple[RetrievedChunk, list[float]]],
    limit: int = 5,
) -> RAGResult:
    """Retrieve relevant chunks and generate an answer with source references."""

    if not query.strip():
        raise ValueError("Query cannot be empty")

    chunks = retrieve_relevant_chunks(
        query=query,
        embedder=embedder,
        candidates=candidates,
        limit=limit,
    )

    if not chunks:
        raise ValueError("No relevant document context was found")

    answer = answer_with_context(
        query=query,
        chunks=chunks,
        llm=llm,
    )

    # Keep one source per document, using its highest similarity score.
    source_scores: dict = {}

    for chunk in chunks:
        current_score = source_scores.get(chunk.document_id)

        if current_score is None or chunk.score > current_score:
            source_scores[chunk.document_id] = chunk.score

    sources = [
        RAGSource(document_id=document_id, score=score)
        for document_id, score in source_scores.items()
    ]

    return RAGResult(
        answer=answer,
        sources=sources,
    )
