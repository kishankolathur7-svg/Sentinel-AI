"""How the API reads and saves data.

Routes only know these Protocols. Today they get the in-memory versions. Later P3's
PostgreSQL versions can replace them in `create_app()` without changing any route.
"""

from __future__ import annotations  # because a method called `list` hides the type `list`

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple, Protocol
from uuid import UUID

from app.auth.models import Role
from app.rag.contracts import ChunkRecord, StoredChunk
from app.schemas.admin import LatestLogin, Person, WaitingRole
from app.schemas.audit import AuditEvent, BlockedRequests, Problem, ProblemKind
from app.schemas.document import Document, DocumentStatus
from app.schemas.error import ErrorDetail
from app.schemas.task import Task, TaskStatus


class IdempotencyConflictError(Exception):
    """The same Idempotency-Key was used again with different data."""


class OwnRoleError(Exception):
    """Admins cannot change their own role, so there is always one left."""


class NoLongerAdminError(Exception):
    """The login token says admin, but this person lost that role in the meantime."""


class ListPosition(NamedTuple):
    """Marks one place in a list sorted newest first. Used to continue on the next page."""

    created_at: datetime
    id: UUID


class TaskSummary(NamedTuple):
    """Totals of one owner's tasks."""

    # Every status is present, also when its count is 0.
    tasks_by_status: dict[TaskStatus, int]
    # From created to completed. None when no task has finished yet.
    average_duration_seconds: float | None
    has_mock_tasks: bool


class DocumentRepository(Protocol):
    def add(self, document: Document) -> None: ...

    def get(self, document_id: UUID, owner_id: UUID) -> Document | None:
        """Return None if it does not exist OR belongs to another user."""
        ...

    def list(
        self,
        owner_id: UUID,
        *,
        status: DocumentStatus | None = None,
        after: ListPosition | None,
        limit: int,
    ) -> list[Document]:
        """This owner's files, newest first (by created_at, then id), starting after `after`."""
        ...

    def set_status(
        self,
        document_id: UUID,
        status: DocumentStatus,
        error: ErrorDetail | None = None,
        *,
        events: Sequence[AuditEvent] = (),
    ) -> bool:
        """Save how the reading went and its audit events: all of them, or nothing.

        False, and no change, if the file was deleted.
        """
        ...

    def delete(
        self, document_id: UUID, owner_id: UUID, *, events: Sequence[AuditEvent] = ()
    ) -> bool:
        """Delete a file's details and pieces, and save the audit events: all, or nothing.

        Tasks about the file stay, without the link to it. False, and no change, if the file does
        not exist OR belongs to another user.
        """
        ...

    def count_own_by_status(self, owner_id: UUID) -> dict[DocumentStatus, int]: ...

    def count_by_status(self) -> dict[DocumentStatus, int]:
        """EVERY user's files. Only for callers whose role was checked."""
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

    def summarize(self, owner_id: UUID) -> TaskSummary: ...

    def update(self, task: Task, *, only_if: TaskStatus, events: Sequence[AuditEvent] = ()) -> bool:
        """Save the progress of a task and its audit events: all of them, or nothing.

        False, and no change, if its status is not `only_if`.
        """
        ...

    def list_unfinished(self, before: datetime) -> list[Task]:
        """EVERY user's queued and running tasks that did not change since `before`."""
        ...

    def count_own_by_status(self, owner_id: UUID) -> dict[TaskStatus, int]: ...

    # The next ones count EVERY user's tasks. Only for callers whose role was checked.

    def count_per_day(
        self, start: datetime, *, days: int, owner_id: UUID | None = None
    ) -> list[int]:
        """New tasks in each period of 24 hours, beginning at `start`.

        With `owner_id` only the tasks of that person, so then everyone may use it.
        """
        ...

    def count_by_status(self, since: datetime) -> dict[TaskStatus, int]:
        """Tasks made since then, by the status they have now."""
        ...

    def count_failures(self, since: datetime) -> dict[str, int]:
        """Failed tasks made since then, by error code."""
        ...


class ChunkRepository(Protocol):
    """Pieces of files, ready for the AI."""

    def replace(self, document: Document, chunks: list[ChunkRecord]) -> None:
        """Save all pieces of one file at once, in place of older ones.

        Nothing is saved for a file that was deleted. The in-memory version cannot know that, so
        the caller must check it afterwards.
        """
        ...

    def list(
        self, owner_id: UUID, embedding_model: str, *, document_id: UUID | None
    ) -> list[StoredChunk]:
        """Pieces of one file, or of all files, but ONLY files of this owner."""
        ...

    def search(
        self,
        owner_id: UUID,
        embedding_model: str,
        question: list[float],
        *,
        document_id: UUID | None,
        limit: int,
    ) -> list[StoredChunk]:
        """Like `list`, but only the `limit` pieces that are most similar to the question.

        The most similar piece comes first. Pieces whose embedding has another length are left out.
        """
        ...


class AuditRepository(Protocol):
    """Every event that is saved, here or by the other repositories, joins one hash chain."""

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
        search: str | None,
        created_from: datetime | None,
        created_to: datetime | None,
        after: ListPosition | None,
        limit: int,
    ) -> list[AuditEvent]:
        """EVERY user's events, newest first (by created_at, then id), starting after `after`.

        Only for callers whose role was checked. `created_from` is included, `created_to` is not.
        `search` is a complete id of a person, task or file, or a trace id.
        """
        ...

    def read_chain(self) -> Iterator[AuditEvent]:
        """EVERY user's events of the hash chain, by their number. Only for checked roles."""
        ...

    def count_unprotected(self) -> int:
        """Events from before the hash chain."""
        ...

    def count_blocked_requests(self, since: datetime) -> list[BlockedRequests]:
        """EVERY user's. Only for callers whose role was checked."""
        ...

    def list_problems(
        self, *, kind: ProblemKind | None, since: datetime, limit: int
    ) -> list[Problem]:
        """EVERY user's, newest first. Only for callers whose role was checked."""
        ...


class PeopleRepository(Protocol):
    """Accounts and roles. Only for callers whose role was checked."""

    def count(self) -> int: ...

    def count_logins(self, since: datetime) -> int:
        """How many people logged in since then."""
        ...

    def latest_logins(self, limit: int) -> list[LatestLogin]: ...

    def list(
        self, *, reader_id: UUID, tasks_since: datetime, after: ListPosition | None, limit: int
    ) -> tuple[list[Person], ListPosition | None]:
        """Newest account first, and where the next page starts (None: there are no more)."""
        ...

    def waiting(self) -> list[WaitingRole]:
        """Emails with a role that does not work yet."""
        ...

    def set_role(
        self, email: str, role: Role, *, actor_id: UUID, trace_id: str, needs_account: bool
    ) -> None:
        """Save the role of this email and an audit event: both, or nothing.

        Raises OwnRoleError or NoLongerAdminError. The second one also if `needs_account` is true
        and the actor has no account. Does nothing if the email already has this role.
        """
        ...


class FileStorage(Protocol):
    """Keeps the uploaded bytes. The file name on disk is the document id, never user input."""

    def save(self, document_id: UUID, content: bytes) -> None: ...

    def read(self, document_id: UUID) -> bytes: ...

    def delete(self, document_id: UUID) -> None:
        """Does nothing if the file is not there."""
        ...


def as_uuid(text: str) -> UUID | None:
    try:
        return UUID(text)
    except ValueError:
        return None


@dataclass(frozen=True)
class Repositories:
    documents: DocumentRepository
    tasks: TaskRepository
    chunks: ChunkRepository
    audit: AuditRepository
    people: PeopleRepository
    files: FileStorage
