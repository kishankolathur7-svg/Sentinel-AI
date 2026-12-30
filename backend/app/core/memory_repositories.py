"""In-memory repositories for development and tests. All data is lost on restart."""

from datetime import datetime
from pathlib import Path
from threading import Lock
from uuid import UUID

from app.core.repositories import IdempotencyConflictError, ListPosition, TaskSummary
from app.schemas.audit import AuditEvent
from app.schemas.document import Document
from app.schemas.task import Task, TaskStatus


class InMemoryDocumentRepository:
    def __init__(self) -> None:
        self._documents: dict[UUID, Document] = {}

    def add(self, document: Document) -> None:
        self._documents[document.id] = document

    def get(self, document_id: UUID, owner_id: UUID) -> Document | None:
        document = self._documents.get(document_id)
        return document if document and document.owner_id == owner_id else None


class InMemoryTaskRepository:
    def __init__(self) -> None:
        self._tasks: dict[UUID, Task] = {}
        self._task_ids_by_key: dict[tuple[UUID, str], UUID] = {}
        # FastAPI runs requests in several threads, so only one may create at a time.
        self._lock = Lock()

    def create(self, task: Task, idempotency_key: str) -> tuple[Task, bool]:
        key = (task.owner_id, idempotency_key)
        with self._lock:
            existing_id = self._task_ids_by_key.get(key)
            if existing_id is None:
                self._tasks[task.id] = task
                self._task_ids_by_key[key] = task.id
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


class InMemoryAuditRepository:
    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    def add(self, event: AuditEvent) -> None:
        self._events.append(event)

    def list_for_task(self, task_id: UUID) -> list[AuditEvent]:
        return [event for event in self._events if event.task_id == task_id]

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
        matches = [
            event
            for event in self._events
            if (event_type is None or event.event_type == event_type)
            and (task_id is None or event.task_id == task_id)
            and (created_from is None or event.created_at >= created_from)
            and (created_to is None or event.created_at < created_to)
            and (after is None or (event.created_at, event.id) < after)
        ]
        matches.sort(key=lambda event: (event.created_at, event.id), reverse=True)
        return matches[:limit]


class LocalFileStorage:
    """Saves uploads in a folder on this computer."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def save(self, document_id: UUID, content: bytes) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        (self._folder / str(document_id)).write_bytes(content)

    def read(self, document_id: UUID) -> bytes:
        return (self._folder / str(document_id)).read_bytes()
