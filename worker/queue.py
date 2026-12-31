"""Task queue abstractions and implementations for the Sentinel-AI worker.

A worker holds a job for a limited time (the lease) and renews it while it works. If the lease ends,
the worker must have died, and another one may take the job. Every claim gets a new attempt number.
Only the worker with the newest number may still change the job, so a slow old worker cannot replace
the answer of a new one.

- ``InMemoryJobQueue``: thread-safe queue for unit and concurrency testing.
- ``PostgresJobQueue``: atomic PostgreSQL queue using ``FOR UPDATE SKIP LOCKED``
  against the existing ``app.tasks``, ``app.jobs``, ``app.documents``, and
  ``app.checkpoints`` tables without requiring schema changes.
"""

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Any, Protocol
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, and_, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert

from app.database.tables import checkpoints, documents, jobs, tasks
from app.schemas.common import utc_now
from app.schemas.document import Document
from app.schemas.error import ErrorDetail
from app.schemas.task import Task, TaskStatus

_task_columns = [column for column in tasks.c if column is not tasks.c.idempotency_key]

FINISHED = (TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED)


class _Next(Enum):
    """What to do with a job that is waiting, or that a worker left behind."""

    RUN = auto()
    WAIT = auto()  # something else is working on the task, for example the API
    CLOSE = auto()  # the task is already finished
    CANCEL = auto()
    GIVE_UP = auto()  # it stopped every worker that tried it


def _decide(state: str, attempts: int, max_attempts: int, status: TaskStatus) -> _Next:
    if status in FINISHED:
        return _Next.CLOSE
    if status == TaskStatus.CANCEL_REQUESTED:
        return _Next.CANCEL
    if state == "QUEUED" and status != TaskStatus.QUEUED:
        return _Next.WAIT
    if attempts >= max_attempts:
        return _Next.GIVE_UP
    return _Next.RUN


def _gave_up(trace_id: str) -> dict[str, Any]:
    return ErrorDetail(
        code="WORKER_LOST",
        message="The task was interrupted too many times. Please try again.",
        trace_id=trace_id,
        retryable=True,
    ).model_dump(mode="json")


@dataclass(frozen=True)
class ClaimedJob:
    """A task atomically claimed by a worker."""

    job_id: UUID
    task: Task
    document: Document | None
    attempts: int
    lease_until: datetime


class JobQueue(Protocol):
    """Queue interface consumed by ``AgentWorker``.

    ``attempt`` is ``ClaimedJob.attempts``. ``heartbeat``, ``complete`` and ``retry_later`` change
    nothing and return False when this worker does not have the job any more.
    """

    def claim_next(self, *, lease_seconds: float, max_attempts: int) -> ClaimedJob | None: ...

    def heartbeat(self, job_id: UUID, *, attempt: int, lease_seconds: float) -> bool: ...

    def is_cancel_requested(self, task_id: UUID) -> bool: ...

    def complete(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        attempt: int,
        status: TaskStatus,
        result: dict[str, Any] | None,
        error: dict[str, Any] | None,
        intent: str | None = None,
        is_mock: bool = True,
    ) -> bool: ...

    def retry_later(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        attempt: int,
        delay_seconds: float,
        error: dict[str, Any] | None = None,
    ) -> bool: ...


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
            ready = [
                job
                for job in self._jobs.values()
                if (job.state == "QUEUED" and job.available_at <= now)
                or (
                    job.state == "RUNNING"
                    and job.lease_until is not None
                    and job.lease_until <= now
                )
            ]
            ready.sort(key=lambda j: (j.available_at, j.job_id))
            for job in ready:
                task = self._tasks[job.task_id]
                decision = _decide(job.state, job.attempts, max_attempts, task.status)
                if decision == _Next.RUN:
                    return self._claim(job, task, now, lease_seconds)
                if decision == _Next.WAIT:
                    job.available_at = now + timedelta(seconds=lease_seconds)
                    continue
                job.state = "DONE"
                job.lease_until = None
                if decision == _Next.CANCEL:
                    self._change(task, now, status=TaskStatus.CANCELLED, completed_at=now)
                elif decision == _Next.GIVE_UP:
                    error = _gave_up(task.trace_id)
                    self._change(task, now, status=TaskStatus.FAILED, error=error, completed_at=now)
            return None

    def _claim(
        self, job: _MemoryJobRecord, task: Task, now: datetime, lease_seconds: float
    ) -> ClaimedJob:
        job.state = "RUNNING"
        job.attempts += 1
        job.heartbeat_at = now
        job.lease_until = now + timedelta(seconds=lease_seconds)
        return ClaimedJob(
            job_id=job.job_id,
            task=self._change(task, now, status=TaskStatus.RUNNING),
            document=self._documents.get(task.document_id) if task.document_id else None,
            attempts=job.attempts,
            lease_until=job.lease_until,
        )

    def _change(self, task: Task, now: datetime, **changes: Any) -> Task:
        changed = task.model_copy(update={**changes, "updated_at": now})
        self._tasks[task.id] = changed
        return changed

    def _held(self, job_id: UUID, attempt: int) -> _MemoryJobRecord | None:
        job = self._jobs.get(job_id)
        if job is None or job.state != "RUNNING" or job.attempts != attempt:
            return None
        return job

    def heartbeat(self, job_id: UUID, *, attempt: int, lease_seconds: float) -> bool:
        now = utc_now()
        with self._lock:
            job = self._held(job_id, attempt)
            if job is None:
                return False
            job.heartbeat_at = now
            job.lease_until = now + timedelta(seconds=lease_seconds)
            return True

    def is_cancel_requested(self, task_id: UUID) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            return task is not None and task.status == TaskStatus.CANCEL_REQUESTED

    def complete(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        attempt: int,
        status: TaskStatus,
        result: dict[str, Any] | None,
        error: dict[str, Any] | None,
        intent: str | None = None,
        is_mock: bool = True,
    ) -> bool:
        now = utc_now()
        is_terminal = status in FINISHED
        with self._lock:
            job = self._held(job_id, attempt)
            if job is None:
                return False
            job.state = "DONE" if is_terminal else status.value
            job.lease_until = None
            task = self._tasks[task_id]
            if task.status in FINISHED:
                return False
            self._change(
                task,
                now,
                status=status,
                result=result,
                error=error,
                intent=intent if intent is not None else task.intent,
                is_mock=is_mock,
                completed_at=now if is_terminal else None,
            )
            return True

    def retry_later(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        attempt: int,
        delay_seconds: float,
        error: dict[str, Any] | None = None,
    ) -> bool:
        now = utc_now()
        with self._lock:
            job = self._held(job_id, attempt)
            if job is None:
                return False
            job.state = "QUEUED"
            job.lease_until = None
            job.available_at = now + timedelta(seconds=delay_seconds)
            task = self._tasks[task_id]
            # A cancelled task keeps its status, so that the next claim ends it.
            if task.status == TaskStatus.RUNNING:
                self._change(task, now, status=TaskStatus.QUEUED, error=error)
            return True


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
        waiting = select(
            func.gen_random_uuid(), tasks.c.id, literal("QUEUED"), literal(0), func.now()
        ).where(tasks.c.status == TaskStatus.QUEUED)
        save = (
            postgres_insert(jobs)
            .from_select(["id", "task_id", "state", "attempts", "available_at"], waiting)
            .on_conflict_do_nothing(index_elements=["task_id"])
            .returning(jobs.c.id)
        )
        with self._engine.begin() as db:
            return len(db.execute(save).all())

    def claim_next(self, *, lease_seconds: float, max_attempts: int) -> ClaimedJob | None:
        while True:
            with self._engine.begin() as db:
                now = _database_time(db)
                job = self._lock_next_job(db, now)
                if job is None:
                    return None
                claimed = self._handle(db, job, now, lease_seconds, max_attempts)
            if claimed is not None:
                return claimed

    def _lock_next_job(self, db: Connection, now: datetime) -> Any:
        """Other workers skip a locked job, so two workers never get the same one."""
        query = (
            select(jobs.c.id, jobs.c.task_id, jobs.c.state, jobs.c.attempts)
            .where(
                or_(
                    and_(jobs.c.state == "QUEUED", jobs.c.available_at <= now),
                    and_(jobs.c.state == "RUNNING", jobs.c.lease_until <= now),
                )
            )
            .order_by(jobs.c.available_at, jobs.c.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        return db.execute(query).one_or_none()

    def _handle(
        self, db: Connection, job: Any, now: datetime, lease_seconds: float, max_attempts: int
    ) -> ClaimedJob | None:
        """Start the job, or put it away. Returns None when there is nothing to run."""
        lease_until = now + timedelta(seconds=lease_seconds)
        query = select(*_task_columns).where(tasks.c.id == job.task_id).with_for_update()
        task = Task(**db.execute(query).mappings().one())

        def change_job(**values: Any) -> None:
            db.execute(update(jobs).where(jobs.c.id == job.id).values(**values))

        def change_task(**values: Any) -> None:
            db.execute(update(tasks).where(tasks.c.id == task.id).values(**values, updated_at=now))

        decision = _decide(job.state, job.attempts, max_attempts, task.status)
        if decision == _Next.WAIT:
            change_job(available_at=lease_until)
            return None
        if decision != _Next.RUN:
            change_job(state="DONE", lease_until=None)
            if decision == _Next.CANCEL:
                change_task(status=TaskStatus.CANCELLED, completed_at=now)
            elif decision == _Next.GIVE_UP:
                error = _gave_up(task.trace_id)
                change_task(status=TaskStatus.FAILED, error=error, completed_at=now)
            return None

        attempts = job.attempts + 1
        change_job(state="RUNNING", attempts=attempts, heartbeat_at=now, lease_until=lease_until)
        change_task(status=TaskStatus.RUNNING)
        document = None
        if task.document_id is not None:
            query = select(documents).where(
                documents.c.id == task.document_id, documents.c.owner_id == task.owner_id
            )
            row = db.execute(query).mappings().one_or_none()
            document = Document(**row) if row else None
        return ClaimedJob(
            job_id=job.id,
            task=task.model_copy(update={"status": TaskStatus.RUNNING, "updated_at": now}),
            document=document,
            attempts=attempts,
            lease_until=lease_until,
        )

    def heartbeat(self, job_id: UUID, *, attempt: int, lease_seconds: float) -> bool:
        with self._engine.begin() as db:
            now = _database_time(db)
            lease_until = now + timedelta(seconds=lease_seconds)
            return _change_held_job(db, job_id, attempt, heartbeat_at=now, lease_until=lease_until)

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
        attempt: int,
        status: TaskStatus,
        result: dict[str, Any] | None,
        error: dict[str, Any] | None,
        intent: str | None = None,
        is_mock: bool = True,
    ) -> bool:
        is_terminal = status in FINISHED
        with self._engine.begin() as db:
            now = _database_time(db)
            state = "DONE" if is_terminal else status.value
            if not _change_held_job(db, job_id, attempt, state=state, lease_until=None):
                return False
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
            change = update(tasks).where(tasks.c.id == task_id, tasks.c.status.not_in(FINISHED))
            return db.execute(change.values(**values)).rowcount == 1

    def retry_later(
        self,
        job_id: UUID,
        task_id: UUID,
        *,
        attempt: int,
        delay_seconds: float,
        error: dict[str, Any] | None = None,
    ) -> bool:
        with self._engine.begin() as db:
            now = _database_time(db)
            available_at = now + timedelta(seconds=delay_seconds)
            if not _change_held_job(
                db, job_id, attempt, state="QUEUED", lease_until=None, available_at=available_at
            ):
                return False
            # A cancelled task keeps its status, so that the next claim ends it.
            db.execute(
                update(tasks)
                .where(tasks.c.id == task_id, tasks.c.status == TaskStatus.RUNNING)
                .values(status=TaskStatus.QUEUED.value, error=error, updated_at=now)
            )
            return True


def _database_time(db: Connection) -> datetime:
    """The clocks of two computers can differ, so all workers use the clock of the database."""
    return db.scalar(select(func.clock_timestamp()))


def _change_held_job(db: Connection, job_id: UUID, attempt: int, **values: Any) -> bool:
    """Change a job, but only for the worker that has it now."""
    change = update(jobs).where(
        jobs.c.id == job_id, jobs.c.state == "RUNNING", jobs.c.attempts == attempt
    )
    return db.execute(change.values(**values)).rowcount == 1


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
