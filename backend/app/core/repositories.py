"""How the API reads and saves data.

Routes only know these Protocols. Today they get the in-memory versions. Later P3's
PostgreSQL versions can replace them in `create_app()` without changing any route.
"""

from __future__ import annotations  # because a method called `list` hides the type `list`

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple, Protocol
from uuid import UUID

from app.rag.contracts import ChunkRecord, StoredChunk
from app.schemas.audit import AuditEvent
from app.schemas.document import Document
from app.schemas.task import Task, TaskStatus


class IdempotencyConflictError(Exception):
    """The same Idempotency-Key was used again with different data."""


class ListPosition(NamedTuple):
    """Marks one place in a list sorted newest first. Used to continue on the next page."""

    created_at: datetime
    id: UUID


class DocumentRepository(Protocol):
    def add(self, document: Document) -> None: ...

    def get(self, document_id: UUID, owner_id: UUID) -> Document | None:
        """Return None if it does not exist OR belongs to another user."""
        ...


class TaskRepository(Protocol):
    def create(
        self, task: Task, idempotency_key: str, *, events: Sequence[AuditEvent] = ()
    ) -> tuple[Task, bool]:
        """Save a task once per owner and key. Returns (task, was_created).

        A new task and its audit events are saved together: all of them, or nothing.

        The same key with the same `request` and `document_id` returns the first task and
        False. The same key with different data raises IdempotencyConflictError. This must be
        safe when two identical calls arrive at the same moment.
        """
        ...

    def get(self, task_id: UUID, owner_id: UUID) -> Task | None:
        """Return None if it does not exist OR belongs to another user."""
        ...

    def list(
        self,
        owner_id: UUID,
        *,
        status: TaskStatus | None,
        after: ListPosition | None,
        limit: int,
    ) -> list[Task]:
        """This owner's tasks, newest first (by created_at, then id), starting after `after`."""
        ...

    def update(self, task: Task, *, only_if: TaskStatus, events: Sequence[AuditEvent] = ()) -> bool:
        """Save the progress of a task and its audit events: all of them, or nothing.

        False, and no change, if its status is not `only_if`.
        """
        ...

    def list_unfinished(self, before: datetime) -> list[Task]:
        """EVERY user's queued and running tasks that did not change since `before`."""
        ...


class ChunkRepository(Protocol):
    """Pieces of files, ready for the AI."""

    def replace(self, document: Document, chunks: list[ChunkRecord]) -> None:
        """Save all pieces of one file at once, in place of older ones."""
        ...

    def list(
        self, owner_id: UUID, embedding_model: str, *, document_id: UUID | None
    ) -> list[StoredChunk]:
        """Pieces of one file, or of all files, but ONLY files of this owner."""
        ...


class AuditRepository(Protocol):
    def add(self, event: AuditEvent) -> None:
        """Events can only be added, never changed or deleted."""
        ...

    def list_for_task(self, task_id: UUID) -> list[AuditEvent]:
        """Oldest first."""
        ...

    def list(
        self,
        *,
        event_type: str | None,
        task_id: UUID | None,
        created_from: datetime | None,
        created_to: datetime | None,
        after: ListPosition | None,
        limit: int,
    ) -> list[AuditEvent]:
        """EVERY user's events, newest first (by created_at, then id), starting after `after`.

        Only for callers whose role was checked. `created_from` is included, `created_to` is not.
        """
        ...


class FileStorage(Protocol):
    """Keeps the uploaded bytes. The file name on disk is the document id, never user input."""

    def save(self, document_id: UUID, content: bytes) -> None: ...

    def read(self, document_id: UUID) -> bytes: ...


@dataclass(frozen=True)
class Repositories:
    documents: DocumentRepository
    tasks: TaskRepository
    chunks: ChunkRepository
    audit: AuditRepository
    files: FileStorage
