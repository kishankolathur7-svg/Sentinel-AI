"""Contracts for connecting RAG processing with document storage."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class ChunkRecord:
    """A document chunk ready to be stored."""

    document_id: UUID
    ordinal: int
    text: str
    embedding: list[float]
    embedding_model: str


@dataclass(frozen=True)
class StoredChunk:
    """A document chunk returned from storage."""

    document_id: UUID
    ordinal: int
    text: str
    embedding: list[float]
    embedding_model: str


class ChunkRepository:
    """Contract for storing and retrieving document chunks."""

    def save_many(self, chunks: list[ChunkRecord]) -> None:
        """Save multiple chunks."""

        raise NotImplementedError

    def search(
        self,
        owner_id: UUID,
        query_embedding: list[float],
        embedding_model: str,
        limit: int = 5,
    ) -> list[StoredChunk]:
        """Find the most similar chunks belonging to one user."""

        raise NotImplementedError
