"""Answers a task from the person's own files, with P2's RAG. P5's agent can replace it."""

from typing import Any

from app.core.interfaces import EmbeddingResponse, RetrievedChunk
from app.core.repositories import ListPosition, Repositories
from app.rag.contracts import StoredChunk
from app.rag.workflow import run_rag_workflow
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
        question = self._ai.embedder.embed(task.request)
        chunks = self._find_chunks(task, document, question)
        try:
            result = run_rag_workflow(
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
            )
        except ValueError as exc:
            raise WorkError(
                "NOTHING_FOUND", "Nothing about this was found in your files. Ask it another way."
            ) from exc

        sources = []
        for source in result.sources:
            found = self._repos.documents.get(source.document_id, owner_id=task.owner_id)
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

    def _wait_for_unread_documents(self, task: Task) -> None:
        after: ListPosition | None = None
        while True:
            found = self._repos.documents.list(task.owner_id, after=after, limit=100)
            for document in found:
                if document.status == DocumentStatus.UNREAD:
                    self._reader.read(document, task.trace_id).result()
            if len(found) < 100:
                break
            after = ListPosition(found[-1].created_at, found[-1].id)


class _AlreadyEmbedded:
    """The question was already sent to the AI once, to find out which model reads it."""

    def __init__(self, question: EmbeddingResponse) -> None:
        self._question = question

    def embed(self, text: str) -> EmbeddingResponse:
        return self._question
