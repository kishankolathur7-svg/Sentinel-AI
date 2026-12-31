"""In-memory repositories for development and tests. All data is lost on restart."""

from __future__ import annotations  # because a method called `list` hides the type `list`

import time
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from uuid import UUID

from app.audit.hash_chain import START, ChainEnd, link_events
from app.auth.models import Role
from app.core.audit import PROBLEM_EVENTS, STOPPED_ANSWER, new_role_event, to_problem
from app.core.repositories import IdempotencyConflictError, ListPosition, TaskSummary, as_uuid
from app.rag.contracts import ChunkRecord, StoredChunk
from app.rag.vector_basics import calculate_cosine_similarity
from app.schemas.admin import LatestLogin, Person, WaitingRole
from app.schemas.audit import AuditEvent, BlockedRequests, Problem, ProblemKind
from app.schemas.document import Document, DocumentStatus
from app.schemas.error import ErrorDetail
from app.schemas.task import Task, TaskStatus


class InMemoryDocumentRepository:
    def __init__(
        self,
        tasks: InMemoryTaskRepository,
        chunks: InMemoryChunkRepository,
        audit: InMemoryAuditRepository,
    ) -> None:
        self._tasks, self._chunks, self._audit = tasks, chunks, audit
        self._documents: dict[UUID, Document] = {}
        self._lock = Lock()

    def add(self, document: Document) -> None:
        self._documents[document.id] = document

    def get(self, document_id: UUID, owner_id: UUID) -> Document | None:
        document = self._documents.get(document_id)
        return document if document and document.owner_id == owner_id else None

    def list(
        self,
        owner_id: UUID,
        *,
        status: DocumentStatus | None = None,
        after: ListPosition | None,
        limit: int,
    ) -> list[Document]:
        with self._lock:
            documents = list(self._documents.values())
        matches = [
            document
            for document in documents
            if document.owner_id == owner_id
            and (status is None or document.status == status)
            and (after is None or (document.created_at, document.id) < after)
        ]
        matches.sort(key=lambda document: (document.created_at, document.id), reverse=True)
        return matches[:limit]

    def set_status(
        self,
        document_id: UUID,
        status: DocumentStatus,
        error: ErrorDetail | None = None,
        *,
        events: Sequence[AuditEvent] = (),
    ) -> bool:
        with self._lock:
            document = self._documents.get(document_id)
            if document is None:
                return False
            changes = {"status": status, "error": error}
            self._documents[document_id] = document.model_copy(update=changes)
            self._audit.add_all(events)
            return True

    def delete(
        self, document_id: UUID, owner_id: UUID, *, events: Sequence[AuditEvent] = ()
    ) -> bool:
        with self._lock:
            if self.get(document_id, owner_id) is None:
                return False
            self._tasks.forget_document(document_id)
            self._chunks.delete(document_id)
            del self._documents[document_id]
            self._audit.add_all(events)
            return True

    def count_own_by_status(self, owner_id: UUID) -> dict[DocumentStatus, int]:
        with self._lock:
            return Counter(d.status for d in self._documents.values() if d.owner_id == owner_id)

    def count_by_status(self) -> dict[DocumentStatus, int]:
        with self._lock:
            return Counter(document.status for document in self._documents.values())


class InMemoryTaskRepository:
    def __init__(self, audit: InMemoryAuditRepository) -> None:
        self._audit = audit
        self._tasks: dict[UUID, Task] = {}
        self._task_ids_by_key: dict[tuple[UUID, str], UUID] = {}
        # FastAPI runs requests in several threads, so only one may create at a time.
        self._lock = Lock()

    def create(
        self, task: Task, idempotency_key: str, *, events: Sequence[AuditEvent] = ()
    ) -> tuple[Task, bool]:
        key = (task.owner_id, idempotency_key)
        with self._lock:
            existing_id = self._task_ids_by_key.get(key)
            if existing_id is None:
                self._tasks[task.id] = task
                self._task_ids_by_key[key] = task.id
                self._audit.add_all(events)
                return task, True

            existing = self._tasks[existing_id]
            same_data = (existing.request, existing.document_id) == (task.request, task.document_id)
            if not same_data:
                raise IdempotencyConflictError
            return existing, False

    def get(self, task_id: UUID, owner_id: UUID) -> Task | None:
        task = self._tasks.get(task_id)
        return task if task and task.owner_id == owner_id else None

    def list(
        self,
        owner_id: UUID,
        *,
        status: TaskStatus | None,
        after: ListPosition | None,
        limit: int,
    ) -> list[Task]:
        with self._lock:
            tasks = list(self._tasks.values())
        matches = [
            task
            for task in tasks
            if task.owner_id == owner_id
            and (status is None or task.status == status)
            and (after is None or (task.created_at, task.id) < after)
        ]
        matches.sort(key=lambda task: (task.created_at, task.id), reverse=True)
        return matches[:limit]

    def summarize(self, owner_id: UUID) -> TaskSummary:
        with self._lock:
            tasks = [task for task in self._tasks.values() if task.owner_id == owner_id]
        counts = dict.fromkeys(TaskStatus, 0)
        for task in tasks:
            counts[task.status] += 1
        durations = [
            (task.completed_at - task.created_at).total_seconds()
            for task in tasks
            if task.completed_at
        ]
        average = sum(durations) / len(durations) if durations else None
        return TaskSummary(counts, average, any(task.is_mock for task in tasks))

    def update(self, task: Task, *, only_if: TaskStatus, events: Sequence[AuditEvent] = ()) -> bool:
        with self._lock:
            if self._tasks[task.id].status != only_if:
                return False
            # Like in the database, the link to a file does not change here.
            document_id = self._tasks[task.id].document_id
            self._tasks[task.id] = task.model_copy(update={"document_id": document_id})
            self._audit.add_all(events)
            return True

    def forget_document(self, document_id: UUID) -> None:
        with self._lock:
            for task in list(self._tasks.values()):
                if task.document_id == document_id:
                    self._tasks[task.id] = task.model_copy(update={"document_id": None})

    def list_unfinished(self, before: datetime) -> list[Task]:
        with self._lock:
            return [
                task
                for task in self._tasks.values()
                if task.status in (TaskStatus.QUEUED, TaskStatus.RUNNING)
                and task.updated_at < before
            ]

    def _made_since(self, since: datetime) -> list[Task]:
        with self._lock:
            return [task for task in self._tasks.values() if task.created_at >= since]

    def count_per_day(
        self, start: datetime, *, days: int, owner_id: UUID | None = None
    ) -> list[int]:
        found = Counter(
            (task.created_at - start) // timedelta(days=1)
            for task in self._made_since(start)
            if owner_id in (None, task.owner_id)
        )
        return [found[day] for day in range(days)]

    def count_own_by_status(self, owner_id: UUID) -> dict[TaskStatus, int]:
        with self._lock:
            return Counter(t.status for t in self._tasks.values() if t.owner_id == owner_id)

    def count_by_status(self, since: datetime) -> dict[TaskStatus, int]:
        return Counter(task.status for task in self._made_since(since))

    def count_failures(self, since: datetime) -> dict[str, int]:
        return Counter(task.error.code for task in self._made_since(since) if task.error)


class InMemoryChunkRepository:
    def __init__(self) -> None:
        self._files: dict[UUID, tuple[UUID, list[StoredChunk]]] = {}
        self._lock = Lock()

    def replace(self, document: Document, chunks: list[ChunkRecord]) -> None:
        stored = [StoredChunk(**vars(chunk)) for chunk in chunks]
        with self._lock:
            self._files[document.id] = (document.owner_id, stored)

    def delete(self, document_id: UUID) -> None:
        with self._lock:
            self._files.pop(document_id, None)

    def list(
        self, owner_id: UUID, embedding_model: str, *, document_id: UUID | None
    ) -> list[StoredChunk]:
        with self._lock:
            files = list(self._files.items())
        return [
            chunk
            for file_id, (file_owner_id, chunks) in files
            if file_owner_id == owner_id and document_id in (None, file_id)
            for chunk in chunks
            if chunk.embedding_model == embedding_model
        ]

    def search(
        self,
        owner_id: UUID,
        embedding_model: str,
        question: list[float],
        *,
        document_id: UUID | None,
        limit: int,
    ) -> list[StoredChunk]:
        found = [
            chunk
            for chunk in self.list(owner_id, embedding_model, document_id=document_id)
            if len(chunk.embedding) == len(question)
        ]
        found.sort(key=lambda chunk: _similarity(question, chunk.embedding), reverse=True)
        return found[:limit]


def _similarity(first: list[float], second: list[float]) -> float:
    try:
        return calculate_cosine_similarity(first, second)
    except ValueError:  # a vector of only zeros is similar to nothing
        return -2


class InMemoryAuditRepository:
    def __init__(self) -> None:
        self._events: list[AuditEvent] = []
        self._end: ChainEnd = START
        self._lock = Lock()

    def add(self, event: AuditEvent) -> None:
        self.add_all([event])

    def add_all(self, events: Sequence[AuditEvent]) -> None:
        with self._lock:
            for event in link_events(events, self._end):
                self._events.append(event)
                self._end = ChainEnd(event.sequence, event.event_hash)

    def read_chain(self) -> Iterator[AuditEvent]:
        return iter(list(self._events))

    def count_unprotected(self) -> int:
        return 0

    def list_for_task(self, task_id: UUID) -> list[AuditEvent]:
        return [event for event in self._events if event.task_id == task_id]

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
        item_id = as_uuid(search) if search else None
        matches = [
            event
            for event in self._events
            if (event_type is None or event.event_type == event_type)
            and (task_id is None or event.task_id == task_id)
            and (
                search is None
                or event.trace_id == search
                or (item_id and item_id in (event.actor_id, event.task_id, event.document_id))
            )
            and (created_from is None or event.created_at >= created_from)
            and (created_to is None or event.created_at < created_to)
            and (after is None or (event.created_at, event.id) < after)
        ]
        matches.sort(key=lambda event: (event.created_at, event.id), reverse=True)
        return matches[:limit]

    def count_blocked_requests(self, since: datetime) -> list[BlockedRequests]:
        found = Counter(
            tuple(event.details.get("violations", []))
            for event in list(self._events)
            if event.event_type == PROBLEM_EVENTS["request"] and event.created_at >= since
        )
        return [BlockedRequests(rules=list(rules), count=count) for rules, count in found.items()]

    def list_problems(
        self, *, kind: ProblemKind | None, since: datetime, limit: int
    ) -> list[Problem]:
        wanted = {PROBLEM_EVENTS[kind]} if kind else set(PROBLEM_EVENTS.values())
        found = [
            event
            for event in list(self._events)
            if event.event_type in wanted
            and event.created_at >= since
            and event.details.get("code") != STOPPED_ANSWER
        ]
        found.sort(key=lambda event: (event.created_at, event.id), reverse=True)
        return [to_problem(event, person=None) for event in found[:limit]]


class InMemoryPeopleRepository:
    """Has no accounts: those are made in Supabase, and test logins have none."""

    def __init__(self, audit: InMemoryAuditRepository) -> None:
        self._audit = audit
        self._roles: dict[str, Role] = {}
        self._lock = Lock()

    def count(self) -> int:
        return 0

    def count_logins(self, since: datetime) -> int:
        return 0

    def latest_logins(self, limit: int) -> list[LatestLogin]:
        return []

    def list(
        self, *, reader_id: UUID, tasks_since: datetime, after: ListPosition | None, limit: int
    ) -> tuple[list[Person], ListPosition | None]:
        return [], None

    def waiting(self) -> list[WaitingRole]:
        with self._lock:
            return [
                WaitingRole(email=email, role=role, has_account=False)
                for email, role in sorted(self._roles.items())
            ]

    def set_role(
        self, email: str, role: Role, *, actor_id: UUID, trace_id: str, needs_account: bool
    ) -> None:
        with self._lock:
            old = self._roles.pop(email, Role.USER)
            if role != Role.USER:
                self._roles[email] = role
            if role != old:
                self._audit.add(
                    new_role_event(old, role, user_id=None, actor_id=actor_id, trace_id=trace_id)
                )


class LocalFileStorage:
    """Saves uploads in a folder on this computer."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def save(self, document_id: UUID, content: bytes) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        (self._folder / str(document_id)).write_bytes(content)

    def read(self, document_id: UUID) -> bytes:
        return (self._folder / str(document_id)).read_bytes()

    def delete(self, document_id: UUID) -> None:
        for _ in range(20):
            try:
                return (self._folder / str(document_id)).unlink(missing_ok=True)
            except PermissionError:  # Windows refuses while the AI or a download reads the file
                time.sleep(0.05)
        (self._folder / str(document_id)).unlink(missing_ok=True)
