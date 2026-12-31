"""PostgreSQL repositories. They behave exactly like the in-memory ones: the tests run on both."""

from __future__ import annotations  # because a method called `list` hides the type `list`

from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import (
    ARRAY,
    Connection,
    Engine,
    Float,
    Select,
    Table,
    cast,
    delete,
    extract,
    func,
    insert,
    literal,
    or_,
    select,
    text,
    tuple_,
    union_all,
    update,
)
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.types import UserDefinedType

from app.audit.hash_chain import START, ChainEnd, link_events
from app.auth.models import Role
from app.core.audit import PROBLEM_EVENTS, STOPPED_ANSWER, new_role_event, to_problem
from app.core.repositories import (
    IdempotencyConflictError,
    ListPosition,
    NoLongerAdminError,
    OwnRoleError,
    TaskSummary,
    as_uuid,
)
from app.database.tables import admins, audit_events, auditors, chunks, documents, tasks, users
from app.rag.contracts import ChunkRecord, StoredChunk
from app.schemas.admin import LatestLogin, Person, WaitingRole
from app.schemas.audit import AuditEvent, BlockedRequests, Problem, ProblemKind
from app.schemas.document import Document, DocumentStatus
from app.schemas.error import ErrorDetail
from app.schemas.task import Task, TaskStatus

# Every column except the key, which is not part of the Task contract.
_task_columns = [column for column in tasks.c if column is not tasks.c.idempotency_key]


def _is_after(table: Table, position: ListPosition):
    """Continue a newest-first list just below this position."""
    return tuple_(table.c.created_at, table.c.id) < tuple_(position.created_at, position.id)


def _count_by(engine: Engine, value, *conditions) -> list[tuple]:
    """How many rows have each value: [(value, count), ...]"""
    found = select(value.label("value")).where(*conditions).subquery()
    query = select(found.c.value, func.count()).group_by(found.c.value)
    with engine.connect() as db:
        return [(row[0], row[1]) for row in db.execute(query)]


# Any fixed number works, as long as nothing else in this database uses it.
_AUDIT_CHAIN_LOCK = 7_203_501
_CHAIN_BATCH = 1000


def _save_events(db: Connection, events: Sequence[AuditEvent]) -> None:
    """The one place that writes audit events, always inside the transaction of the caller.

    Call it last: until the transaction ends, every other writer of audit events waits. Otherwise
    two events saved at the same moment would both follow the same event.
    """
    if not events:
        return
    db.execute(select(func.pg_advisory_xact_lock(_AUDIT_CHAIN_LOCK)))
    last = db.execute(
        select(audit_events.c.sequence, audit_events.c.event_hash)
        .where(audit_events.c.sequence.is_not(None))
        .order_by(audit_events.c.sequence.desc())
        .limit(1)
    ).one_or_none()
    linked = link_events(events, ChainEnd(*last) if last else START)
    db.execute(insert(audit_events), [event.model_dump() for event in linked])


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

    def list(
        self,
        owner_id: UUID,
        *,
        status: DocumentStatus | None = None,
        after: ListPosition | None,
        limit: int,
    ) -> list[Document]:
        query = select(documents).where(documents.c.owner_id == owner_id)
        if status is not None:
            query = query.where(documents.c.status == status)
        if after is not None:
            query = query.where(_is_after(documents, after))
        query = query.order_by(documents.c.created_at.desc(), documents.c.id.desc()).limit(limit)
        with self._engine.connect() as db:
            return [Document(**row) for row in db.execute(query).mappings()]

    def set_status(
        self,
        document_id: UUID,
        status: DocumentStatus,
        error: ErrorDetail | None = None,
        *,
        events: Sequence[AuditEvent] = (),
    ) -> bool:
        change = (
            update(documents)
            .where(documents.c.id == document_id)
            .values(status=status, error=error.model_dump() if error else None)
            .returning(documents.c.id)
        )
        with self._engine.begin() as db:
            if db.execute(change).one_or_none() is None:
                return False
            _save_events(db, events)
            return True

    def delete(
        self, document_id: UUID, owner_id: UUID, *, events: Sequence[AuditEvent] = ()
    ) -> bool:
        # Locked first, so that nobody can add pieces or tasks to this file in the meantime.
        find = (
            select(documents.c.id)
            .where(documents.c.id == document_id, documents.c.owner_id == owner_id)
            .with_for_update()
        )
        with self._engine.begin() as db:
            if db.execute(find).one_or_none() is None:
                return False
            unlink = update(tasks).where(tasks.c.document_id == document_id)
            db.execute(unlink.values(document_id=None))
            db.execute(delete(chunks).where(chunks.c.document_id == document_id))
            db.execute(delete(documents).where(documents.c.id == document_id))
            _save_events(db, events)
            return True

    def count_own_by_status(self, owner_id: UUID) -> dict[DocumentStatus, int]:
        return dict(_count_by(self._engine, documents.c.status, documents.c.owner_id == owner_id))

    def count_by_status(self) -> dict[DocumentStatus, int]:
        return dict(_count_by(self._engine, documents.c.status))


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

    def count_per_day(
        self, start: datetime, *, days: int, owner_id: UUID | None = None
    ) -> list[int]:
        day = func.floor(extract("epoch", tasks.c.created_at - start) / 86_400)
        end = start + timedelta(days=days)
        only = [tasks.c.created_at >= start, tasks.c.created_at < end]
        if owner_id is not None:
            only.append(tasks.c.owner_id == owner_id)
        found = {int(day): n for day, n in _count_by(self._engine, day, *only)}
        return [found.get(number, 0) for number in range(days)]

    def count_own_by_status(self, owner_id: UUID) -> dict[TaskStatus, int]:
        return dict(_count_by(self._engine, tasks.c.status, tasks.c.owner_id == owner_id))

    def count_by_status(self, since: datetime) -> dict[TaskStatus, int]:
        return dict(_count_by(self._engine, tasks.c.status, tasks.c.created_at >= since))

    def count_failures(self, since: datetime) -> dict[str, int]:
        code = tasks.c.error["code"].astext
        return dict(
            _count_by(self._engine, code, tasks.c.created_at >= since, tasks.c.error.is_not(None))
        )


class _Vector(UserDefinedType):
    """The type of the pgvector extension."""

    cache_ok = True

    def get_col_spec(self) -> str:
        return "vector"


class PostgresChunkRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def replace(self, document: Document, records: list[ChunkRecord]) -> None:
        rows = [{"id": uuid4(), **vars(record)} for record in records]
        # Two servers can read the same file at the same moment. The lock lets the second one wait.
        # `key_share` still lets people make tasks about this file.
        still_there = (
            select(documents.c.id)
            .where(documents.c.id == document.id)
            .with_for_update(key_share=True)
        )
        with self._engine.begin() as db:
            if db.execute(still_there).one_or_none() is None:
                return
            db.execute(delete(chunks).where(chunks.c.document_id == document.id))
            if rows:
                db.execute(insert(chunks), rows)

    def list(
        self, owner_id: UUID, embedding_model: str, *, document_id: UUID | None
    ) -> list[StoredChunk]:
        query = _select_chunks(owner_id, embedding_model, document_id)
        return self._read(query.order_by(chunks.c.document_id, chunks.c.ordinal))

    def search(
        self,
        owner_id: UUID,
        embedding_model: str,
        question: list[float],
        *,
        document_id: UUID | None,
        limit: int,
    ) -> list[StoredChunk]:
        # First only the pieces of this owner. Otherwise the database would unpack the embeddings of
        # everyone to check their length.
        mine = _select_chunks(owner_id, embedding_model, document_id)
        mine = mine.cte("mine").prefix_with("MATERIALIZED")
        # <=> is the cosine distance of pgvector: 0 for the same direction, 2 for the opposite.
        # It looks at every piece of this owner, so it always finds the best ones.
        asked = cast(cast(question, ARRAY(Float)), _Vector)
        distance = cast(mine.c.embedding, _Vector).op("<=>", return_type=Float)(asked)
        query = (
            select(mine)
            .where(func.cardinality(mine.c.embedding) == len(question))
            .order_by(distance, mine.c.document_id, mine.c.ordinal)
            .limit(limit)
        )
        return self._read(query)

    def _read(self, query: Select) -> list[StoredChunk]:
        with self._engine.connect() as db:
            return [StoredChunk(**row) for row in db.execute(query).mappings()]


def _select_chunks(owner_id: UUID, embedding_model: str, document_id: UUID | None) -> Select:
    """The one place that decides whose pieces can be read."""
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
    )
    if document_id is not None:
        query = query.where(chunks.c.document_id == document_id)
    return query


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
        search: str | None,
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
        if search is not None:
            matches = events.trace_id == search
            if item_id := as_uuid(search):
                ids = (events.actor_id, events.task_id, events.document_id)
                matches = or_(matches, *(column == item_id for column in ids))
            query = query.where(matches)
        if created_from is not None:
            query = query.where(events.created_at >= created_from)
        if created_to is not None:
            query = query.where(events.created_at < created_to)
        if after is not None:
            query = query.where(_is_after(audit_events, after))
        query = query.order_by(events.created_at.desc(), events.id.desc()).limit(limit)
        with self._engine.connect() as db:
            return [AuditEvent(**row) for row in db.execute(query).mappings()]

    def read_chain(self) -> Iterator[AuditEvent]:
        last = 0
        while True:
            query = (
                select(audit_events)
                .where(audit_events.c.sequence > last)
                .order_by(audit_events.c.sequence)
                .limit(_CHAIN_BATCH)
            )
            with self._engine.connect() as db:
                rows = db.execute(query).mappings().all()
            for row in rows:
                yield AuditEvent(**row)
            if len(rows) < _CHAIN_BATCH:
                return
            last = rows[-1]["sequence"]

    def count_unprotected(self) -> int:
        query = select(func.count()).where(audit_events.c.sequence.is_(None))
        with self._engine.connect() as db:
            return db.scalar(query)

    def count_blocked_requests(self, since: datetime) -> list[BlockedRequests]:
        events = audit_events.c
        groups = _count_by(
            self._engine,
            events.details["violations"],
            events.event_type == PROBLEM_EVENTS["request"],
            events.created_at >= since,
        )
        return [BlockedRequests(rules=rules or [], count=count) for rules, count in groups]

    def list_problems(
        self, *, kind: ProblemKind | None, since: datetime, limit: int
    ) -> list[Problem]:
        events = audit_events.c
        wanted = [PROBLEM_EVENTS[kind]] if kind else list(PROBLEM_EVENTS.values())
        # The server is the actor when a task fails, so the person is the owner of the task.
        person = func.coalesce(events.actor_id, tasks.c.owner_id)
        query = (
            select(audit_events, users.c.name.label("person"))
            .outerjoin(tasks, tasks.c.id == events.task_id)
            .outerjoin(users, users.c.id == person)
            .where(
                events.event_type.in_(wanted),
                events.created_at >= since,
                events.details["code"].astext.is_distinct_from(STOPPED_ANSWER),
            )
            .order_by(events.created_at.desc(), events.id.desc())
            .limit(limit)
        )
        with self._engine.connect() as db:
            rows = [dict(row) for row in db.execute(query).mappings()]
        return [to_problem(person=row.pop("person"), event=AuditEvent(**row)) for row in rows]


# The table that gives each role. Everyone else is a user.
_ROLE_TABLES = {Role.ADMIN: admins, Role.AUDITOR: auditors}


class PostgresPeopleRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def count(self) -> int:
        with self._engine.connect() as db:
            return db.scalar(select(func.count()).select_from(users))

    def count_logins(self, since: datetime) -> int:
        with self._engine.connect() as db:
            return db.scalar(select(func.count()).where(users.c.last_login_at >= since))

    def latest_logins(self, limit: int) -> list[LatestLogin]:
        name = func.coalesce(users.c.name, users.c.email, "No name").label("name")
        query = (
            select(users.c.id, name, users.c.last_login_at)
            .where(users.c.last_login_at.is_not(None))
            .order_by(users.c.last_login_at.desc(), users.c.id)
            .limit(limit)
        )
        with self._engine.connect() as db:
            return [LatestLogin(**row) for row in db.execute(query).mappings()]

    def list(
        self, *, reader_id: UUID, tasks_since: datetime, after: ListPosition | None, limit: int
    ) -> tuple[list[Person], ListPosition | None]:
        made = (
            select(func.count())
            .where(tasks.c.owner_id == users.c.id, tasks.c.created_at >= tasks_since)
            .scalar_subquery()
        )
        query = select(users, made.label("tasks"))
        if after is not None:
            query = query.where(_is_after(users, after))
        # One more than asked, to find out whether another page exists.
        query = query.order_by(users.c.created_at.desc(), users.c.id.desc()).limit(limit + 1)
        with self._engine.connect() as db:
            rows = db.execute(query).all()
        people = [
            Person(
                id=row.id,
                email=row.email,
                name=row.name,
                role=row.role,
                is_you=row.id == reader_id,
                last_login_at=row.last_login_at,
                tasks=row.tasks,
            )
            for row in rows[:limit]
        ]
        if len(rows) <= limit:
            return people, None
        return people, ListPosition(rows[limit - 1].created_at, rows[limit - 1].id)

    def waiting(self) -> list[WaitingRole]:
        given = union_all(
            *(
                select(table.c.email, literal(role.value).label("role"))
                for role, table in _ROLE_TABLES.items()
            )
        ).subquery()
        query = (
            select(given.c.email, given.c.role, users.c.role.label("active"))
            .outerjoin(users, _email_of(users) == given.c.email)
            # Admins first: someone in both tables is an admin.
            .order_by(given.c.email, given.c.role)
        )
        found: dict[str, WaitingRole] = {}
        works: set[str] = set()
        with self._engine.connect() as db:
            for email, role, active in db.execute(query):
                if active == role:
                    works.add(email)
                found.setdefault(
                    email, WaitingRole(email=email, role=role, has_account=active is not None)
                )
        return [person for email, person in found.items() if email not in works]

    def set_role(
        self, email: str, role: Role, *, actor_id: UUID, trace_id: str, needs_account: bool
    ) -> None:
        with self._engine.begin() as db:
            # One change at a time. Otherwise two admins could remove each other at the same moment.
            db.execute(text("LOCK TABLE app.admins IN SHARE ROW EXCLUSIVE MODE"))
            actor = db.execute(select(users).where(users.c.id == actor_id)).one_or_none()
            is_admin = actor.role == Role.ADMIN if actor else not needs_account
            if not is_admin:
                raise NoLongerAdminError
            if actor and actor.email and actor.email.strip().lower() == email:
                raise OwnRoleError

            given = [
                known
                for known, table in _ROLE_TABLES.items()
                if db.scalar(select(table.c.email).where(table.c.email == email))
            ]
            wanted = [] if role == Role.USER else [role]
            if given == wanted:
                return
            # First add, then delete, so that nobody is without a role in between.
            for known in wanted:
                if known not in given:
                    db.execute(insert(_ROLE_TABLES[known]).values(email=email))
            for known in given:
                if known not in wanted:
                    table = _ROLE_TABLES[known]
                    db.execute(delete(table).where(table.c.email == email))
            user_id = db.scalar(select(users.c.id).where(_email_of(users) == email).limit(1))
            old = given[0] if given else Role.USER
            event = new_role_event(old, role, user_id=user_id, actor_id=actor_id, trace_id=trace_id)
            _save_events(db, [event])


def _email_of(table: Table):
    """Written like in `admins` and `auditors`."""
    return func.lower(func.btrim(table.c.email))
