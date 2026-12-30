"""Task queue abstractions and implementations for the Sentinel-AI worker.

- ``InMemoryJobQueue``: thread-safe queue for unit and concurrency testing.
- ``PostgresJobQueue``: atomic PostgreSQL queue using ``FOR UPDATE SKIP LOCKED``
  against the existing ``app.tasks``, ``app.jobs``, ``app.documents``, and
  ``app.checkpoints`` tables without requiring schema changes.
"""

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol
from uuid import UUID, uuid4

from sqlalchemy import Engine, and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert

from app.database.tables import checkpoints, documents, jobs, tasks
from app.schemas.common import utc_now
from app.schemas.document import Document
from app.schemas.task import Task, TaskStatus

_task_columns = [column for column in tasks.c if column is not tasks.c.idempotency_key]


@dataclass(frozen=True)
class ClaimedJob:
    """A task atomically claimed by a worker."""

    job_id: UUID
    task: Task
    document: Document | None
    attempts: int
    lease_until: datetime


class JobQueue(Protocol):
    """Queue interface consumed by ``AgentWorker``."""

    def claim_next(self, *, lease_seconds: float, max_attempts: int) -> ClaimedJob | None: ...

    def heartbeat(self, job_id: UUID, *, lease_seconds: float) -> None: ...

    def is_cancel_requested(self, task_id: UUID) -> bool: ...

    def complete(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        status: TaskStatus,
        result: dict[str, Any] | None,
        error: dict[str, Any] | None,
        intent: str | None = None,
        is_mock: bool = True,
    ) -> None: ...

    def retry_later(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        delay_seconds: float,
        error: dict[str, Any] | None = None,
    ) -> None: ...


class InMemoryCheckpointStore:
    """Thread-safe in-memory checkpoint store matching ``CheckpointStore``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[UUID, dict[str, Any]] = {}

    def save(self, task_id: UUID, state: dict[str, Any], version: int) -> None:
        with self._lock:
            self._data[task_id] = dict(state)

    def load(self, task_id: UUID) -> dict[str, Any] | None:
        with self._lock:
            snapshot = self._data.get(task_id)
            return dict(snapshot) if snapshot is not None else None


@dataclass
class _MemoryJobRecord:
    job_id: UUID
    task_id: UUID
    state: str
    attempts: int
    available_at: datetime
    lease_until: datetime | None = None
    heartbeat_at: datetime | None = None


class InMemoryJobQueue:
    """Thread-safe in-memory implementation of ``JobQueue`` with atomic claiming."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[UUID, Task] = {}
        self._documents: dict[UUID, Document] = {}
        self._jobs: dict[UUID, _MemoryJobRecord] = {}

    def enqueue(self, task: Task, document: Document | None = None) -> UUID:
        with self._lock:
            self._tasks[task.id] = task
            if document is not None:
                self._documents[document.id] = document
            job_id = uuid4()
            self._jobs[job_id] = _MemoryJobRecord(
                job_id=job_id,
                task_id=task.id,
                state="QUEUED",
                attempts=0,
                available_at=utc_now(),
            )
            return job_id

    def get_task(self, task_id: UUID) -> Task | None:
        with self._lock:
            return self._tasks.get(task_id)

    def request_cancel(self, task_id: UUID) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is not None:
                self._tasks[task_id] = task.model_copy(
                    update={
                        "status": TaskStatus.CANCEL_REQUESTED,
                        "updated_at": utc_now(),
                    }
                )

    def claim_next(self, *, lease_seconds: float, max_attempts: int) -> ClaimedJob | None:
        now = utc_now()
        with self._lock:
            eligible = [
                job
                for job in self._jobs.values()
                if job.attempts < max_attempts
                and (
                    (job.state == "QUEUED" and job.available_at <= now)
                    or (
                        job.state == "RUNNING"
                        and job.lease_until is not None
                        and job.lease_until <= now
                    )
                )
            ]
            if not eligible:
                return None

            eligible.sort(key=lambda j: (j.available_at, j.job_id))
            job = eligible[0]
            task = self._tasks[job.task_id]
            if task.status in (
                TaskStatus.SUCCEEDED,
                TaskStatus.FAILED,
                TaskStatus.CANCELLED,
            ):
                job.state = "DONE"
                return None

            job.state = "RUNNING"
            job.attempts += 1
            job.heartbeat_at = now
            job.lease_until = now + timedelta(seconds=lease_seconds)

            running_task = task.model_copy(
                update={
                    "status": TaskStatus.RUNNING,
                    "updated_at": now,
                }
            )
            self._tasks[task.id] = running_task

            document = (
                self._documents.get(task.document_id) if task.document_id is not None else None
            )
            return ClaimedJob(
                job_id=job.job_id,
                task=running_task,
                document=document,
                attempts=job.attempts,
                lease_until=job.lease_until,
            )

    def heartbeat(self, job_id: UUID, *, lease_seconds: float) -> None:
        now = utc_now()
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None and job.state == "RUNNING":
                job.heartbeat_at = now
                job.lease_until = now + timedelta(seconds=lease_seconds)

    def is_cancel_requested(self, task_id: UUID) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            return task is not None and task.status == TaskStatus.CANCEL_REQUESTED

    def complete(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        status: TaskStatus,
        result: dict[str, Any] | None,
        error: dict[str, Any] | None,
        intent: str | None = None,
        is_mock: bool = True,
    ) -> None:
        now = utc_now()
        is_terminal = status in (TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED)
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job.state = "DONE" if is_terminal else status.value
                job.lease_until = None
            task = self._tasks.get(task_id)
            if task is not None:
                self._tasks[task_id] = task.model_copy(
                    update={
                        "status": status,
                        "result": result,
                        "error": error,
                        "intent": intent if intent is not None else task.intent,
                        "is_mock": is_mock,
                        "updated_at": now,
                        "completed_at": now if is_terminal else None,
                    }
                )

    def retry_later(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        delay_seconds: float,
        error: dict[str, Any] | None = None,
    ) -> None:
        now = utc_now()
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job.state = "QUEUED"
                job.lease_until = None
                job.available_at = now + timedelta(seconds=delay_seconds)
            task = self._tasks.get(task_id)
            if task is not None:
                self._tasks[task_id] = task.model_copy(
                    update={
                        "status": TaskStatus.QUEUED,
                        "error": error,
                        "updated_at": now,
                    }
                )


class PostgresCheckpointStore:
    """Persist agent checkpoints in ``app.checkpoints`` using SQLAlchemy Core."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save(self, task_id: UUID, state: dict[str, Any], version: int) -> None:
        now = utc_now()
        stmt = (
            postgres_insert(checkpoints)
            .values(task_id=task_id, state=state, version=version, updated_at=now)
            .on_conflict_do_update(
                index_elements=["task_id"],
                set_={"state": state, "version": version, "updated_at": now},
            )
        )
        with self._engine.begin() as db:
            db.execute(stmt)

    def load(self, task_id: UUID) -> dict[str, Any] | None:
        query = select(checkpoints.c.state).where(checkpoints.c.task_id == task_id)
        with self._engine.connect() as db:
            row = db.execute(query).one_or_none()
        return dict(row[0]) if row is not None else None


class PostgresJobQueue:
    """Atomic PostgreSQL task queue backed by ``app.tasks`` and ``app.jobs``."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def enqueue_queued_tasks(self) -> int:
        """Create missing ``app.jobs`` rows for tasks currently in ``QUEUED`` status."""
        now = utc_now()
        with self._engine.begin() as db:
            queued_ids = db.execute(
                select(tasks.c.id).where(tasks.c.status == TaskStatus.QUEUED.value)
            ).scalars()
            inserted = 0
            for task_id in queued_ids:
                stmt = (
                    postgres_insert(jobs)
                    .values(
                        id=uuid4(),
                        task_id=task_id,
                        state="QUEUED",
                        lease_until=None,
                        heartbeat_at=None,
                        attempts=0,
                        available_at=now,
                    )
                    .on_conflict_do_nothing(index_elements=["task_id"])
                )
                result = db.execute(stmt)
                inserted += result.rowcount or 0
            return inserted

    def claim_next(self, *, lease_seconds: float, max_attempts: int) -> ClaimedJob | None:
        now = utc_now()
        lease_until = now + timedelta(seconds=lease_seconds)

        with self._engine.begin() as db:
            claim_query = (
                select(jobs.c.id, jobs.c.task_id, jobs.c.attempts)
                .where(
                    and_(
                        jobs.c.attempts < max_attempts,
                        or_(
                            and_(jobs.c.state == "QUEUED", jobs.c.available_at <= now),
                            and_(jobs.c.state == "RUNNING", jobs.c.lease_until <= now),
                        ),
                    )
                )
                .order_by(jobs.c.available_at, jobs.c.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            job_row = db.execute(claim_query).mappings().one_or_none()
            if job_row is None:
                return None

            new_attempts = job_row["attempts"] + 1
            db.execute(
                update(jobs)
                .where(jobs.c.id == job_row["id"])
                .values(
                    state="RUNNING",
                    attempts=new_attempts,
                    heartbeat_at=now,
                    lease_until=lease_until,
                )
            )

            task_row = (
                db.execute(select(*_task_columns).where(tasks.c.id == job_row["task_id"]))
                .mappings()
                .one()
            )

            db.execute(
                update(tasks)
                .where(tasks.c.id == job_row["task_id"])
                .values(status=TaskStatus.RUNNING.value, updated_at=now)
            )

            doc_row = None
            if task_row["document_id"] is not None:
                doc_row = (
                    db.execute(
                        select(documents).where(
                            documents.c.id == task_row["document_id"],
                            documents.c.owner_id == task_row["owner_id"],
                        )
                    )
                    .mappings()
                    .one_or_none()
                )

        task_dict = dict(task_row)
        task_dict["status"] = TaskStatus.RUNNING
        task_dict["updated_at"] = now
        task = Task(**task_dict)
        document = Document(**doc_row) if doc_row is not None else None
        return ClaimedJob(
            job_id=job_row["id"],
            task=task,
            document=document,
            attempts=new_attempts,
            lease_until=lease_until,
        )

    def heartbeat(self, job_id: UUID, *, lease_seconds: float) -> None:
        now = utc_now()
        with self._engine.begin() as db:
            db.execute(
                update(jobs)
                .where(jobs.c.id == job_id, jobs.c.state == "RUNNING")
                .values(
                    heartbeat_at=now,
                    lease_until=now + timedelta(seconds=lease_seconds),
                )
            )

    def is_cancel_requested(self, task_id: UUID) -> bool:
        query = select(tasks.c.status).where(tasks.c.id == task_id)
        with self._engine.connect() as db:
            status = db.execute(query).scalar_one_or_none()
        return status == TaskStatus.CANCEL_REQUESTED.value

    def complete(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        status: TaskStatus,
        result: dict[str, Any] | None,
        error: dict[str, Any] | None,
        intent: str | None = None,
        is_mock: bool = True,
    ) -> None:
        now = utc_now()
        is_terminal = status in (TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED)
        with self._engine.begin() as db:
            db.execute(
                update(jobs)
                .where(jobs.c.id == job_id)
                .values(state="DONE" if is_terminal else status.value, lease_until=None)
            )
            values: dict[str, Any] = {
                "status": status.value,
                "result": result,
                "error": error,
                "is_mock": is_mock,
                "updated_at": now,
                "completed_at": now if is_terminal else None,
            }
            if intent is not None:
                values["intent"] = intent
            db.execute(update(tasks).where(tasks.c.id == task_id).values(**values))

    def retry_later(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        delay_seconds: float,
        error: dict[str, Any] | None = None,
    ) -> None:
        now = utc_now()
        with self._engine.begin() as db:
            db.execute(
                update(jobs)
                .where(jobs.c.id == job_id)
                .values(
                    state="QUEUED",
                    lease_until=None,
                    available_at=now + timedelta(seconds=delay_seconds),
                )
            )
            db.execute(
                update(tasks)
                .where(tasks.c.id == task_id)
                .values(status=TaskStatus.QUEUED.value, error=error, updated_at=now)
            )


def ensure_job_row(engine: Engine, task_id: UUID) -> None:
    """Helper to insert a QUEUED job row for a task without duplicating existing rows."""
    stmt = (
        postgres_insert(jobs)
        .values(
            id=uuid4(),
            task_id=task_id,
            state="QUEUED",
            lease_until=None,
            heartbeat_at=None,
            attempts=0,
            available_at=utc_now(),
        )
        .on_conflict_do_nothing(index_elements=["task_id"])
    )
    with engine.begin() as db:
        db.execute(stmt)
