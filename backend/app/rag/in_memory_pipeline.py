"""In-memory integration of document processing and RAG answering."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from app.core.interfaces import Embedder, LLMGateway, RetrievedChunk
from app.rag.document_processing import process_document
from app.rag.protected_pipeline import ProtectedRAGPipeline
from app.rag.results import RAGResult
from app.rag.workflow import run_rag_workflow
from app.schemas.document import ContentType


class InMemoryRAGPipeline:
    """Process documents and answer questions using in-memory chunks."""

    def __init__(
        self,
        embedder: Embedder,
        llm: LLMGateway,
    ) -> None:
        self.embedder = embedder
        self.llm = llm
        self.candidates: list[tuple[RetrievedChunk, list[float]]] = []

    @classmethod
    def protected(
        cls,
        embedder: Embedder,
        llm: LLMGateway,
        *,
        audit: Callable[[str, dict[str, Any]], None],
    ) -> ProtectedRAGPipeline:
        """Create a pipeline requiring trusted document authorization."""
        return ProtectedRAGPipeline(
            embedder,
            llm,
            audit=audit,
        )

    def add_document(
        self,
        document_id: UUID,
        content: bytes,
        content_type: ContentType,
    ) -> int:
        """Extract, chunk and embed a document."""

        processed_chunks = process_document(
            content=content,
            content_type=content_type,
            embedder=self.embedder,
        )

        for processed in processed_chunks:
            chunk = RetrievedChunk(
                document_id=document_id,
                text=processed.text,
                score=0.0,
            )

            self.candidates.append((chunk, processed.vector))

        return len(processed_chunks)

    def answer(
        self,
        query: str,
        limit: int = 5,
    ) -> RAGResult:
        """Retrieve relevant chunks and generate an answer."""

        return run_rag_workflow(
            query=query,
            embedder=self.embedder,
            llm=self.llm,
            candidates=self.candidates,
            limit=limit,
        )
