"""Response models for retrieval-augmented generation."""

from dataclasses import dataclass
from uuid import UUID

from app.core.interfaces import LLMResponse


@dataclass(frozen=True)
class RAGSource:
    """Identify a document chunk used to generate an answer."""

    document_id: UUID
    score: float
    chunk_text: str


@dataclass(frozen=True)
class RAGResult:
    """An LLM answer together with its supporting document sources."""

    answer: LLMResponse
    sources: list[RAGSource]
