"""PostgreSQL repositories. They behave exactly like the in-memory ones: the tests run on both."""

from __future__ import annotations  # because a method called `list` hides the type `list`

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, Table, delete, insert, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert

from app.core.repositories import IdempotencyConflictError, ListPosition
from app.database.tables import audit_events, chunks, documents, tasks
from app.rag.contracts import ChunkRecord, StoredChunk
from app.schemas.audit import AuditEvent
from app.schemas.document import Document
from app.schemas.task import Task, TaskStatus

# Every column except the key, which is not part of the Task contract.
_task_columns = [column for column in tasks.c if column is not tasks.c.idempotency_key]


def _is_after(table: Table, position: ListPosition):
    """Continue a newest-first list just below this position."""
    return tuple_(table.c.created_at, table.c.id) < tuple_(position.created_at, position.id)


def _save_events(db: Connection, events: Sequence[AuditEvent]) -> None:
    """The one place that writes audit events, always inside the transaction of the caller."""
    if events:
        db.execute(insert(audit_events), [event.model_dump() for event in events])


class PostgresDocumentRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, document: Document) -> None:
        with self._engine.begin() as db:
            db.execute(insert(documents).values(document.model_dump()))

    def get(self, document_id: UUID, owner_id: UUID) -> Document | None:
        query = select(documents).where(
            documents.c.id == document_id, documents.c.owner_id == owner_id
        )
        with self._engine.connect() as db:
            row = db.execute(query).mappings().one_or_none()
        return Document(**row) if row else None


class PostgresTaskRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create(
        self, task: Task, idempotency_key: str, *, events: Sequence[AuditEvent] = ()
    ) -> tuple[Task, bool]:
        # When two identical calls race, the unique constraint lets only one insert succeed.
        save = (
            postgres_insert(tasks)
            .values(**task.model_dump(), idempotency_key=idempotency_key)
            .on_conflict_do_nothing(index_elements=["owner_id", "idempotency_key"])
            .returning(tasks.c.id)
        )
        with self._engine.begin() as db:
            if db.execute(save).one_or_none():
                _save_events(db, events)
                return task, True

        query = select(*_task_columns).where(
            tasks.c.owner_id == task.owner_id, tasks.c.idempotency_key == idempotency_key
        )
        with self._engine.connect() as db:
            existing = Task(**db.execute(query).mappings().one())
        if (existing.request, existing.document_id) != (task.request, task.document_id):
            raise IdempotencyConflictError
        return existing, False

    def get(self, task_id: UUID, owner_id: UUID) -> Task | None:
        query = select(*_task_columns).where(tasks.c.id == task_id, tasks.c.owner_id == owner_id)
        with self._engine.connect() as db:
            row = db.execute(query).mappings().one_or_none()
        return Task(**row) if row else None

    def list(
        self,
        owner_id: UUID,
        *,
        status: TaskStatus | None,
        after: ListPosition | None,
        limit: int,
    ) -> list[Task]:
        query = select(*_task_columns).where(tasks.c.owner_id == owner_id)
        if status is not None:
            query = query.where(tasks.c.status == status)
        if after is not None:
            query = query.where(_is_after(tasks, after))
        query = query.order_by(tasks.c.created_at.desc(), tasks.c.id.desc()).limit(limit)
        with self._engine.connect() as db:
            return [Task(**row) for row in db.execute(query).mappings()]

    def update(self, task: Task, *, only_if: TaskStatus, events: Sequence[AuditEvent] = ()) -> bool:
        values = task.model_dump(
            include={"status", "intent", "result", "error", "updated_at", "completed_at"}
        )
        change = (
            update(tasks)
            .where(tasks.c.id == task.id, tasks.c.status == only_if)
            .values(values)
            .returning(tasks.c.id)
        )
        with self._engine.begin() as db:
            if db.execute(change).one_or_none() is None:
                return False
            _save_events(db, events)
            return True

    def list_unfinished(self, before: datetime) -> list[Task]:
        query = select(*_task_columns).where(
            tasks.c.status.in_([TaskStatus.QUEUED, TaskStatus.RUNNING]),
            tasks.c.updated_at < before,
        )
        with self._engine.connect() as db:
            return [Task(**row) for row in db.execute(query).mappings()]


class PostgresChunkRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def replace(self, document: Document, records: list[ChunkRecord]) -> None:
        with self._engine.begin() as db:
            db.execute(delete(chunks).where(chunks.c.document_id == document.id))
            db.execute(insert(chunks), [{"id": uuid4(), **vars(record)} for record in records])

    def list(
        self, owner_id: UUID, embedding_model: str, *, document_id: UUID | None
    ) -> list[StoredChunk]:
        query = (
            select(
                chunks.c.document_id,
                chunks.c.ordinal,
                chunks.c.text,
                chunks.c.embedding,
                chunks.c.embedding_model,
            )
            .join(documents, documents.c.id == chunks.c.document_id)
            .where(documents.c.owner_id == owner_id, chunks.c.embedding_model == embedding_model)
            .order_by(chunks.c.document_id, chunks.c.ordinal)
        )
        if document_id is not None:
            query = query.where(chunks.c.document_id == document_id)
        with self._engine.connect() as db:
            return [StoredChunk(**row) for row in db.execute(query).mappings()]


class PostgresAuditRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, event: AuditEvent) -> None:
        with self._engine.begin() as db:
            _save_events(db, [event])

    def list_for_task(self, task_id: UUID) -> list[AuditEvent]:
        query = (
            select(audit_events)
            .where(audit_events.c.task_id == task_id)
            .order_by(audit_events.c.created_at, audit_events.c.id)
        )
        with self._engine.connect() as db:
            return [AuditEvent(**row) for row in db.execute(query).mappings()]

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
        events = audit_events.c
        query = select(audit_events)
        if event_type is not None:
            query = query.where(events.event_type == event_type)
        if task_id is not None:
            query = query.where(events.task_id == task_id)
        if created_from is not None:
            query = query.where(events.created_at >= created_from)
        if created_to is not None:
            query = query.where(events.created_at < created_to)
        if after is not None:
            query = query.where(_is_after(audit_events, after))
        query = query.order_by(events.created_at.desc(), events.id.desc()).limit(limit)
        with self._engine.connect() as db:
            return [AuditEvent(**row) for row in db.execute(query).mappings()]
