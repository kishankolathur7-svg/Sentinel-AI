"""Answers a task from the person's own files, with P2's RAG. P5's agent can replace it."""

from typing import Any

from app.core.audit import new_audit_event
from app.core.interfaces import EmbeddingResponse, RetrievedChunk
from app.core.repositories import ListPosition, Repositories
from app.rag.contracts import StoredChunk
from app.rag.safe_workflow import run_safe_rag_workflow
from app.reliability.exceptions import SentinelError
from app.safety.rag_safety import validate_question
from app.schemas.document import Document, DocumentStatus
from app.schemas.task import AnswerSource, Task, TaskAnswer
from app.services.ai import AI
from app.services.document_reader import DocumentReader, clean_text
from app.services.errors import WorkError

# More than the RAG uses, so that it still has a choice.
SEARCH_LIMIT = 20


class FileAnswers:
    """An `AgentRunner`."""

    def __init__(self, repositories: Repositories, ai: AI, reader: DocumentReader) -> None:
        self._repos = repositories
        self._ai = ai
        self._reader = reader

    def run(self, task: Task, document: Document | None) -> dict[str, Any]:
        def audit(event_type: str, details: dict) -> None:
            self._repos.audit.add(
                new_audit_event(
                    event_type,
                    actor_id=task.owner_id,
                    task_id=task.id,
                    document_id=task.document_id,
                    trace_id=task.trace_id,
                    details=details,
                )
            )

        if not validate_question(task.request).allowed:
            audit("safety.rag_blocked", {"stage": "input"})
            raise WorkError(
                "RAG_SAFETY_BLOCKED",
                "The request could not be answered safely.",
            )

        if document is not None and (
            document.owner_id != task.owner_id or document.id != task.document_id
        ):
            audit("safety.rag_blocked", {"stage": "authorization"})
            raise WorkError(
                "RAG_SAFETY_BLOCKED",
                "The request could not be answered safely.",
            )

        if task.document_id is not None and document is None:
            audit("safety.rag_blocked", {"stage": "missing_document"})
            raise WorkError(
                "RAG_SAFETY_BLOCKED",
                "The request could not be answered safely.",
            )

        question = self._ai.embedder.embed(task.request)
        chunks = self._find_chunks(task, document, question)

        authorized_ids = {
            chunk.document_id
            for chunk in chunks
            if self._repos.documents.get(chunk.document_id, owner_id=task.owner_id) is not None
            and (task.document_id is None or chunk.document_id == task.document_id)
        }
        try:
            result = run_safe_rag_workflow(
                query=task.request,
                embedder=_AlreadyEmbedded(question),
                llm=self._ai.llm,
                candidates=[
                    (
                        RetrievedChunk(document_id=chunk.document_id, text=chunk.text, score=0),
                        chunk.embedding,
                    )
                    for chunk in chunks
                ],
                authorized_document_ids=authorized_ids,
                audit=audit,
            )
        except SentinelError as exc:
            raise WorkError(
                exc.error_code,
                exc.default_message,
                retryable=exc.retryable,
            ) from None
        except ValueError as exc:
            raise WorkError(
                "NOTHING_FOUND", "Nothing about this was found in your files. Ask it another way."
            ) from exc

        sources = []
        for source in result.sources:
            found = self._repos.documents.get(source.document_id, owner_id=task.owner_id)
            if found is None:
                audit("safety.rag_blocked", {"stage": "source_authorization"})
                raise WorkError(
                    "RAG_SAFETY_BLOCKED",
                    "The request could not be answered safely.",
                )
            if found:
                sources.append(
                    AnswerSource(document_id=found.id, filename=found.filename, score=source.score)
                )
        return TaskAnswer(
            answer=clean_text(result.answer.text), model=result.answer.model, sources=sources
        ).model_dump(mode="json")

    def _find_chunks(
        self, task: Task, document: Document | None, question: EmbeddingResponse
    ) -> list[StoredChunk]:
        """The pieces that fit the question best. The RAG chooses again from these."""

        def search() -> list[StoredChunk]:
            return self._repos.chunks.search(
                task.owner_id,
                question.model,
                question.vector,
                document_id=document.id if document else None,
                limit=SEARCH_LIMIT,
            )

        if document is None:
            self._wait_for_unread_documents(task)
        chunks = search()
        if document and not chunks:
            # Still being read, never read, or read for another AI model.
            self._reader.read(document, task.trace_id).result()
            chunks = search()
        if not chunks:
            raise WorkError(
                "NO_FILES", "Add a file to your task. The AI answers only from your own files."
            )
        return chunks

    def _read(self, document: Document, trace_id: str) -> None:
        """One bad file must not stop a question about all the others."""
        try:
            self._reader.read(document, trace_id).result()
        except WorkError as exc:
            if exc.retryable:  # the AI did not answer, so it would not answer the question either
                raise

    def _wait_for_unread_documents(self, task: Task) -> None:
        after: ListPosition | None = None
        while True:
            found = self._repos.documents.list(task.owner_id, after=after, limit=100)
            for document in found:
                if document.status == DocumentStatus.UNREAD:
                    self._read(document, task.trace_id)
            if len(found) < 100:
                break
            after = ListPosition(found[-1].created_at, found[-1].id)


class _AlreadyEmbedded:
    """The question was already sent to the AI once, to find out which model reads it."""

    def __init__(self, question: EmbeddingResponse) -> None:
        self._question = question

    def embed(self, text: str) -> EmbeddingResponse:
        return self._question
