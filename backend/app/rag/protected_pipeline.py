"""Protected document ingestion and RAG execution."""

from collections.abc import Callable, Collection
from typing import Any
from uuid import UUID

from app.core.interfaces import Embedder, LLMGateway, RetrievedChunk
from app.rag.chunking import chunk_text
from app.rag.document_processing import (
    ProcessedChunk,
    _chunk_csv_text,
    _embed_chunks,
)
from app.rag.extraction import extract_csv, extract_pdf, extract_txt
from app.rag.results import RAGResult
from app.rag.safe_workflow import RAGSafetyError, run_safe_rag_workflow
from app.reliability.embedding_validation import validate_embedding_batch
from app.reliability.exceptions import SentinelError
from app.safety.rag_safety import (
    prepare_document_for_embedding,
    validate_question,
)
from app.schemas.document import ContentType
from app.services.errors import WorkError

AuditCallback = Callable[[str, dict[str, Any]], None]


class DocumentExtractionError(RAGSafetyError):
    error_code = "FILE_UNREADABLE"
    default_message = "The document could not be read."


class EmptyDocumentError(RAGSafetyError):
    error_code = "NO_TEXT_IN_FILE"
    default_message = "No readable text was found in the document."


def ingest_protected_document(
    content: bytes,
    content_type: ContentType,
    embedder: Embedder,
    *,
    audit: AuditCallback,
    chunk_size: int = 500,
    overlap: int = 50,
    batch_size: int = 32,
) -> list[ProcessedChunk]:
    """Extract and validate privacy before sending text to embeddings."""

    extractors = {
        ContentType.TXT: extract_txt,
        ContentType.CSV: extract_csv,
        ContentType.PDF: extract_pdf,
    }

    extractor = extractors.get(content_type)

    if extractor is None:
        audit("safety.document_blocked", {"stage": "content_type"})
        raise RAGSafetyError()

    try:
        extracted = extractor(content)
    except Exception:
        audit("reliability.document_failed", {"stage": "extraction"})
        raise DocumentExtractionError() from None

    if not extracted.strip():
        audit("reliability.document_failed", {"stage": "empty_document"})
        raise EmptyDocumentError()

    privacy = prepare_document_for_embedding(extracted)

    if not privacy.allowed or privacy.processed_text is None:
        audit(
            "safety.document_blocked",
            {
                "stage": "privacy",
                "violations": list(privacy.violations),
            },
        )
        raise RAGSafetyError()

    approved_text = privacy.processed_text

    audit(
        "safety.document_privacy_passed",
        {"action": privacy.action.value},
    )

    try:
        if content_type == ContentType.CSV:
            chunks = _chunk_csv_text(approved_text, chunk_size, overlap)
        else:
            chunks = chunk_text(approved_text, chunk_size, overlap)

        if not chunks:
            raise ValueError("No document chunks")

        embeddings = _embed_chunks(
            chunks=chunks,
            embedder=embedder,
            batch_size=batch_size,
        )

        embeddings = validate_embedding_batch(
            embeddings,
            expected_count=len(chunks),
        )

        processed = [
            ProcessedChunk(
                ordinal=index,
                text=chunk,
                vector=embedding.vector,
                embedding_model=embedding.model,
                is_mock=embedding.is_mock,
            )
            for index, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True))
        ]

    except WorkError:
        audit(
            "reliability.document_failed",
            {"stage": "chunking_or_embedding"},
        )
        raise
    except SentinelError as exc:
        audit(
            "reliability.document_failed",
            {"stage": "chunking_or_embedding", "error_code": exc.error_code},
        )
        raise
    except Exception:
        audit(
            "reliability.document_failed",
            {"stage": "chunking_or_embedding"},
        )
        raise RAGSafetyError() from None

    audit(
        "safety.document_ingestion_passed",
        {"chunk_count": len(processed)},
    )

    return processed


class ProtectedRAGPipeline:
    """Protected RAG pipeline for server-authorized documents."""

    def __init__(
        self,
        embedder: Embedder,
        llm: LLMGateway,
        *,
        audit: AuditCallback,
    ) -> None:
        if not callable(audit):
            raise TypeError("Audit callback is required")

        self.embedder = embedder
        self.llm = llm
        self.audit = audit
        self._candidates: list[tuple[RetrievedChunk, list[float]]] = []

    def add_document(
        self,
        document_id: UUID,
        content: bytes,
        content_type: ContentType,
        *,
        authorized_document_ids: Collection[UUID],
    ) -> int:
        if document_id not in authorized_document_ids:
            self.audit(
                "safety.document_blocked",
                {"stage": "authorization"},
            )
            raise RAGSafetyError()

        processed = ingest_protected_document(
            content,
            content_type,
            self.embedder,
            audit=self.audit,
        )

        candidates = [
            (
                RetrievedChunk(
                    document_id=document_id,
                    text=item.text,
                    score=0.0,
                ),
                item.vector,
            )
            for item in processed
        ]

        self._candidates = [
            item for item in self._candidates if item[0].document_id != document_id
        ] + candidates

        return len(processed)

    def answer(
        self,
        query: str,
        *,
        authorized_document_ids: Collection[UUID],
        limit: int = 5,
    ) -> RAGResult:
        if not validate_question(query).allowed:
            self.audit(
                "safety.rag_blocked",
                {"stage": "input"},
            )
            raise RAGSafetyError()

        candidates = [
            item for item in self._candidates if item[0].document_id in authorized_document_ids
        ]

        if not candidates:
            self.audit(
                "safety.rag_blocked",
                {"stage": "no_authorized_context"},
            )
            raise RAGSafetyError()

        try:
            result = run_safe_rag_workflow(
                query=query,
                embedder=self.embedder,
                llm=self.llm,
                candidates=candidates,
                authorized_document_ids=authorized_document_ids,
                audit=self.audit,
                limit=limit,
            )
        except SentinelError:
            raise

        self.audit(
            "evaluation.rag_passed",
            {"method": "verbatim_grounding"},
        )

        return result
