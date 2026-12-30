"""Reads uploaded files for the AI, after the upload was answered: a long file can take minutes."""

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock
from uuid import UUID

from app.core.audit import new_audit_event
from app.core.repositories import Repositories
from app.rag.contracts import ChunkRecord
from app.rag.protected_pipeline import ingest_protected_document
from app.reliability.exceptions import SentinelError
from app.schemas.audit import AuditEvent
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.error import ErrorDetail
from app.services.ai import AI
from app.services.errors import SERVER_PROBLEM, WorkError, file_deleted

logger = logging.getLogger("sentinel")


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
        try:
            count = self._save_chunks(document, trace_id)
            done = self._event("document.processed", document, trace_id, {"chunks": count})
            if not self._repos.documents.set_status(
                document.id, DocumentStatus.READY, events=[done]
            ):
                self._repos.chunks.replace(document, [])  # nothing of a deleted file may stay
                raise file_deleted()
        except WorkError as exc:
            self._fail(document, trace_id, exc)
            raise
        except Exception:
            logger.exception("Reading a file failed, trace_id=%s", trace_id)
            self._fail(document, trace_id, WorkError("INTERNAL_ERROR", SERVER_PROBLEM))
            raise
        finally:
            with self._lock:
                self._reading.pop(document.id, None)

    def _save_chunks(self, document: Document, trace_id: str) -> int:
        try:
            content = self._repos.files.read(document.id)
        except FileNotFoundError as exc:
            raise WorkError(
                "FILE_MISSING", "This file is not on this server any more. Upload it again."
            ) from exc
        try:
            processed = ingest_protected_document(
                content,
                document.content_type,
                self._ai.embedder,
                audit=lambda event, details: self._repos.audit.add(
                    self._event(event, document, trace_id, details)
                ),
            )
        except SentinelError as exc:
            raise WorkError(
                exc.error_code,
                exc.default_message,
                retryable=exc.retryable,
            ) from None
        except WorkError:
            raise  # the AI failed, not the file
        except Exception as exc:  # damaged files make the PDF library fail in many ways
            logger.warning("A file could not be read: %s", type(exc).__name__)
            raise _unreadable(document.content_type) from exc
        if not processed:
            raise WorkError(
                "NO_TEXT_IN_FILE", "No text was found in this file. A scan or photo cannot be read."
            )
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

    def _fail(self, document: Document, trace_id: str, reason: WorkError) -> None:
        error = ErrorDetail(
            code=reason.code,
            message=reason.message,
            trace_id=trace_id,
            retryable=reason.retryable,
        )
        event = self._event("document.failed", document, trace_id, {"code": reason.code})
        self._repos.documents.set_status(document.id, DocumentStatus.FAILED, error, events=[event])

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


def _unreadable(content_type: ContentType) -> WorkError:
    if content_type == ContentType.PDF:
        message = "This PDF could not be read. It may be damaged or locked with a password."
    else:
        message = "This file could not be read. Save it with UTF-8 encoding, then upload it again."
    return WorkError("FILE_UNREADABLE", message)
