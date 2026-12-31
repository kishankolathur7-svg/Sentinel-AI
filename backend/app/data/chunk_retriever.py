"""Finds the pieces of a person's files that fit a question. A `Retriever` for P5's agent."""

from uuid import UUID

from app.core.interfaces import Embedder, RetrievedChunk
from app.core.repositories import ChunkRepository
from app.rag.retrieval import rank_chunks


class ChunkRetriever:
    def __init__(self, embedder: Embedder, chunks: ChunkRepository) -> None:
        self._embedder = embedder
        self._chunks = chunks

    def search(self, owner_id: UUID, query: str, limit: int = 5) -> list[RetrievedChunk]:
        """The best pieces first, ONLY from files of this owner."""
        question = self._embedder.embed(query)
        found = self._chunks.search(
            owner_id, question.model, question.vector, document_id=None, limit=limit
        )
        candidates = [
            (
                RetrievedChunk(document_id=chunk.document_id, text=chunk.text, score=0),
                chunk.embedding,
            )
            for chunk in found
        ]
        return rank_chunks(question.vector, candidates, limit=limit)
