"""How the API reads and saves data.

Routes only know these Protocols. Today they get the in-memory versions. Later P3's
PostgreSQL versions can replace them in `create_app()` without changing any route.
"""

from datetime import datetime
from typing import NamedTuple, Protocol
from uuid import UUID

from app.schemas.audit import AuditEvent
from app.schemas.document import Document
from app.schemas.task import Task, TaskStatus


class IdempotencyConflictError(Exception):
    """The same Idempotency-Key was used again with different data."""


class TaskPosition(NamedTuple):
    """Marks one place in the task list. Used to continue on the next page."""

    created_at: datetime
    id: UUID


class DocumentRepository(Protocol):
    def add(self, document: Document) -> None: ...

    def get(self, document_id: UUID, owner_id: UUID) -> Document | None:
        """Return None if it does not exist OR belongs to another user."""
        ...


class TaskRepository(Protocol):
    def create(self, task: Task, idempotency_key: str) -> tuple[Task, bool]:
        """Save a task once per owner and key. Returns (task, was_created).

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
        after: TaskPosition | None,
        limit: int,
    ) -> list[Task]:
        """This owner's tasks, newest first (by created_at, then id), starting after `after`."""
        ...


class AuditRepository(Protocol):
    def add(self, event: AuditEvent) -> None:
        """Events can only be added, never changed or deleted."""
        ...

    def list_for_task(self, task_id: UUID) -> list[AuditEvent]:
        """Oldest first."""
        ...


class FileStorage(Protocol):
    """Keeps the uploaded bytes. The file name on disk is the document id, never user input."""

    def save(self, document_id: UUID, content: bytes) -> None: ...

    def read(self, document_id: UUID) -> bytes: ...
