"""Shared workflow context and result structures for Sentinel-AI."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.core.interfaces import Embedder, LLMGateway, RetrievedChunk, Retriever
from app.core.repositories import ChunkRepository
from app.safety.safety_pipeline import SafetyPipeline
from app.schemas.document import Document
from app.schemas.task import Task


@dataclass
class WorkflowContext:
    """Inputs and optional teammate dependencies passed to a workflow."""

    task: Task
    document: Document | None = None
    document_bytes: bytes | None = None
    extracted_text: str | None = None
    llm: LLMGateway | None = None
    embedder: Embedder | None = None
    retriever: Retriever | None = None
    chunk_repository: ChunkRepository | None = None
    rag_candidates: list[tuple[RetrievedChunk, list[float]]] = field(default_factory=list)
    authorized_document_ids: set[UUID] | None = None
    audit_callback: Callable[[str, dict[str, Any]], None] | None = None
    safety_pipeline: SafetyPipeline = field(default_factory=SafetyPipeline)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WorkflowResult:
    """Normalized JSON-serializable output returned by every workflow."""

    workflow: str
    intent: str
    summary: str
    data: dict[str, Any] = field(default_factory=dict)
    sources: list[dict[str, Any]] = field(default_factory=list)
    is_mock: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow": self.workflow,
            "intent": self.intent,
            "summary": self.summary,
            "data": dict(self.data),
            "sources": list(self.sources),
            "is_mock": self.is_mock,
        }
