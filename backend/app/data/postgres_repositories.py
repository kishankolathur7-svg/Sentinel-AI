"""PostgreSQL repositories. They behave exactly like the in-memory ones: the tests run on both."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, Table, func, insert, select, tuple_
from sqlalchemy.dialects.postgresql import insert as postgres_insert

from app.core.repositories import IdempotencyConflictError, ListPosition, TaskSummary
from app.database.tables import audit_events, documents, tasks
from app.schemas.audit import AuditEvent
from app.schemas.document import Document
from app.schemas.task import Task, TaskStatus

# Every column except the key, which is not part of the Task contract.
_task_columns = [column for column in tasks.c if column is not tasks.c.idempotency_key]


def _is_after(table: Table, position: ListPosition):
    """Continue a newest-first list just below this position."""
    return tuple_(table.c.created_at, table.c.id) < tuple_(position.created_at, position.id)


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

    def create(self, task: Task, idempotency_key: str) -> tuple[Task, bool]:
        # When two identical calls race, the unique constraint lets only one insert succeed.
        save = (
            postgres_insert(tasks)
            .values(**task.model_dump(), idempotency_key=idempotency_key)
            .on_conflict_do_nothing(index_elements=["owner_id", "idempotency_key"])
            .returning(tasks.c.id)
        )
        with self._engine.begin() as db:
            if db.execute(save).one_or_none():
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

    def summarize(self, owner_id: UUID) -> TaskSummary:
        seconds = func.extract("epoch", tasks.c.completed_at - tasks.c.created_at)
        mine = tasks.c.owner_id == owner_id
        by_status = select(tasks.c.status, func.count()).where(mine).group_by(tasks.c.status)
        totals = select(func.avg(seconds), func.bool_or(tasks.c.is_mock)).where(mine)
        with self._engine.connect() as db:
            counts = dict.fromkeys(TaskStatus, 0)
            for status, count in db.execute(by_status):
                counts[TaskStatus(status)] = count
            average, has_mock_tasks = db.execute(totals).one()
        return TaskSummary(
            counts, None if average is None else float(average), bool(has_mock_tasks)
        )


class PostgresAuditRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, event: AuditEvent) -> None:
        with self._engine.begin() as db:
            db.execute(insert(audit_events).values(event.model_dump()))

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
