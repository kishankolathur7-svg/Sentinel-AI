"""Reads uploaded files for the AI, after the upload was answered: a long file can take minutes."""

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock
from typing import Any
from uuid import UUID

from app.core.audit import new_audit_event
from app.core.repositories import Repositories
from app.rag.contracts import ChunkRecord
from app.rag.document_processing import ProcessedChunk
from app.rag.protected_pipeline import (
    DocumentExtractionError,
    EmptyDocumentError,
    ingest_protected_document,
)
from app.rag.safe_workflow import RAGSafetyError
from app.reliability.exceptions import SentinelError
from app.schemas.audit import AuditEvent
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.error import ErrorDetail
from app.services.ai import AI, unavailable
from app.services.errors import SERVER_PROBLEM, WorkError, file_deleted

logger = logging.getLogger("sentinel")

# What P4's check says about a file. Its other events repeat our own, such as document.processed.
SAFETY_EVENTS = {
    "safety.document_privacy_passed",
    "safety.document_blocked",
    "safety.document_ingestion_passed",
}


class DocumentReader:
    def __init__(self, repositories: Repositories, ai: AI) -> None:
        self._repos = repositories
        self._ai = ai
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="read-file")
        self._reading: dict[UUID, Future[None]] = {}
        self._lock = Lock()

    def read(self, document: Document, trace_id: str) -> Future[None]:
        """Start reading. While a file is being read, asking again returns the same work."""
        with self._lock:
            if document.id not in self._reading:
                self._reading[document.id] = self._pool.submit(self._read, document, trace_id)
            return self._reading[document.id]

    def stop(self) -> None:
        self._pool.shutdown()

    def _read(self, document: Document, trace_id: str) -> None:
        checks: list[AuditEvent] = []
        try:
            count = self._save_chunks(document, trace_id, checks)
            done = self._event("document.processed", document, trace_id, {"chunks": count})
            if not self._repos.documents.set_status(
                document.id, DocumentStatus.READY, events=[*checks, done]
            ):
                self._repos.chunks.replace(document, [])  # nothing of a deleted file may stay
                raise file_deleted()
        except WorkError as exc:
            self._fail(document, trace_id, exc, checks)
            raise
        except Exception:
            logger.exception("Reading a file failed, trace_id=%s", trace_id)
            self._fail(document, trace_id, WorkError("INTERNAL_ERROR", SERVER_PROBLEM), checks)
            raise
        finally:
            with self._lock:
                self._reading.pop(document.id, None)

    def _save_chunks(self, document: Document, trace_id: str, checks: list[AuditEvent]) -> int:
        """Adds the results of the safety check to `checks`, also when it stops the file."""
        try:
            content = self._repos.files.read(document.id)
        except FileNotFoundError as exc:
            raise WorkError(
                "FILE_MISSING", "This file is not on this server any more. Upload it again."
            ) from exc
        found: list[tuple[str, dict[str, Any]]] = []
        try:
            processed = self._check_and_embed(content, document.content_type, found)
        finally:
            checks += [
                self._event(event_type, document, trace_id, details)
                for event_type, details in found
                if event_type in SAFETY_EVENTS
            ]
        self._repos.chunks.replace(
            document,
            [
                ChunkRecord(
                    document_id=document.id,
                    ordinal=chunk.ordinal,
                    text=clean_text(chunk.text),
                    embedding=chunk.vector,
                    embedding_model=chunk.embedding_model,
                )
                for chunk in processed
            ],
        )
        return len(processed)

    def _check_and_embed(
        self, content: bytes, content_type: ContentType, found: list[tuple[str, dict[str, Any]]]
    ) -> list[ProcessedChunk]:
        """P4's check hides or stops private details before the AI gets the text."""
        try:
            return ingest_protected_document(
                content,
                content_type,
                self._ai.embedder,
                audit=lambda event_type, details: found.append((event_type, details)),
            )
        except EmptyDocumentError as exc:
            raise _stopped(["invalid_document"]) from exc
        except DocumentExtractionError as exc:
            raise _unreadable(content_type) from exc
        except RAGSafetyError as exc:
            # The error is the same for every reason. Its last event says what happened.
            _, details = found[-1]
            cause = exc.__context__
            if details["stage"] == "privacy":
                raise _stopped(details["violations"]) from exc
            if details["stage"] == "extraction":
                logger.warning("A file could not be read: %s", type(cause).__name__)
                raise _unreadable(content_type) from exc
            if isinstance(cause, WorkError):
                raise cause from None  # the AI failed, not the file
            if isinstance(cause, SentinelError):
                raise unavailable() from exc
            raise
        except SentinelError as exc:
            raise unavailable() from exc

    def _fail(
        self, document: Document, trace_id: str, reason: WorkError, checks: list[AuditEvent]
    ) -> None:
        error = ErrorDetail(
            code=reason.code,
            message=reason.message,
            trace_id=trace_id,
            retryable=reason.retryable,
        )
        event = self._event("document.failed", document, trace_id, {"code": reason.code})
        self._repos.documents.set_status(
            document.id, DocumentStatus.FAILED, error, events=[*checks, event]
        )

    def _event(
        self, event_type: str, document: Document, trace_id: str, details: dict
    ) -> AuditEvent:
        return new_audit_event(
            event_type,
            actor_id=None,
            trace_id=trace_id,
            document_id=document.id,
            details=details,
        )


def clean_text(text: str) -> str:
    """PostgreSQL cannot store null characters or broken letters, which some PDF files contain."""
    return text.replace("\0", "").encode("utf-8", "ignore").decode("utf-8")


def _stopped(violations: list[str]) -> WorkError:
    if violations == ["invalid_document"]:
        return WorkError(
            "NO_TEXT_IN_FILE",
            "No readable text was found in this file. A scan or photo cannot be read.",
        )
    if violations == ["document_too_large"]:
        return WorkError(
            "FILE_TOO_LONG",
            "This file has more than a million characters. Split it into smaller files.",
        )
    return WorkError(
        "FILE_BLOCKED",
        "A safety check stopped this file, because it may contain a password, or a card, Aadhaar "
        "or PAN number. Other long rows of numbers can look like that too. Remove them, then "
        "upload the file again.",
    )


def _unreadable(content_type: ContentType) -> WorkError:
    if content_type == ContentType.PDF:
        message = "This PDF could not be read. It may be damaged or locked with a password."
    else:
        message = "This file could not be read. Save it with UTF-8 encoding, then upload it again."
    return WorkError("FILE_UNREADABLE", message)
