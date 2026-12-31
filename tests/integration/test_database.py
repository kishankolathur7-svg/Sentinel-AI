"""Things only a real database can prove. Skipped unless TEST_DATABASE_URL is set."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import insert, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.audit import new_audit_event
from app.core.config import Settings
from app.data.postgres_repositories import PostgresTaskRepository
from app.database.tables import SCHEMA, metadata, p4_execution_approvals
from app.main import create_app, stop_background_work
from app.rag.contracts import ChunkRecord
from app.safety.approval_security import ApprovalBinding
from app.safety.postgres_approval_security import PostgresApprovalConsumer
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.error import ErrorDetail
from app.schemas.task import Task, TaskStatus


def make_task(owner_id, **changes):
    now = utc_now()
    values = {
        "id": uuid4(),
        "owner_id": owner_id,
        "document_id": None,
        "request": "hello",
        "status": TaskStatus.QUEUED,
        "intent": None,
        "result": None,
        "error": None,
        "is_mock": True,
        "trace_id": "t",
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
    }
    return Task(**values | changes)


@pytest.fixture
def settings(postgres_url, tmp_path):
    return Settings(
        _env_file=None,
        app_env="development",
        dev_auth_enabled=True,
        database_url=postgres_url,
        artifact_root=tmp_path / "uploads",
    )


@pytest.fixture
def engine(app):
    return app.state.engine


def test_data_is_still_there_after_a_restart(
    client, settings, alice, login, upload, create_task, finished
):
    document = upload(alice).json()
    task = finished(alice, create_task(alice, document_id=document["id"]))
    assert task["status"] == "SUCCEEDED"
    document = client.get(f"documents/{document['id']}", headers=alice).json()
    assert document["status"] == "READY"

    restarted = create_app(settings)
    after = TestClient(restarted, base_url=str(client.base_url))

    def headers(username):
        token = after.post("dev/login", json={"username": username}).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    assert after.get(f"documents/{document['id']}", headers=headers("alice")).json() == document
    assert after.get(f"tasks/{task['id']}", headers=headers("alice")).json() == task
    events = after.get("audit/events", headers=headers("auditor")).json()["items"]
    assert {event["event_type"] for event in events} == {
        "document.uploaded",
        "safety.document_privacy_passed",
        "document.processed",
        "safety.document_ingestion_passed",
        "task.created",
        "safety.input_passed",
        "task.started",
        "safety.rag_passed",
        "task.succeeded",
    }
    chunks = restarted.state.repositories.chunks.list(
        UUID(task["owner_id"]), "mock", document_id=UUID(document["id"])
    )
    assert [chunk.embedding for chunk in chunks] == [[1.0, 0.0, 0.0]]
    stop_background_work(restarted)
    restarted.state.engine.dispose()


def test_a_finished_task_comes_back_exactly_the_same(engine):
    repository, owner_id = PostgresTaskRepository(engine), uuid4()
    task = make_task(
        owner_id,
        status=TaskStatus.FAILED,
        result={"rows": 3, "mean": 1.5, "names": ["a", None]},
        error=ErrorDetail(code="X", message="Broken", trace_id="t", retryable=False),
        completed_at=utc_now(),
    )
    repository.create(task, "key")
    assert repository.get(task.id, owner_id) == task


def test_identical_calls_at_the_same_moment_create_one_task(engine):
    repository, owner_id = PostgresTaskRepository(engine), uuid4()
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(
            pool.map(lambda _: repository.create(make_task(owner_id), "key"), range(100))
        )
    assert len({task.id for task, _ in results}) == 1
    assert [was_created for _, was_created in results].count(True) == 1


def test_a_task_is_never_saved_without_its_audit_events(app, engine):
    repository, owner_id = PostgresTaskRepository(engine), uuid4()
    audit = app.state.repositories.audit

    def event(event_type, task):
        return new_audit_event(event_type, actor_id=None, trace_id="t", task_id=task.id, details={})

    task = make_task(owner_id)
    created = event("task.created", task)
    with pytest.raises(DBAPIError):  # the same event twice cannot be saved
        repository.create(task, "key", events=[created, created])
    assert repository.get(task.id, owner_id) is None
    assert audit.list_for_task(task.id) == []

    assert repository.create(task, "key", events=[created]) == (task, True)
    assert repository.create(make_task(owner_id), "key", events=[created]) == (task, False)
    running = task.model_copy(update={"status": TaskStatus.RUNNING})
    with pytest.raises(DBAPIError):
        repository.update(running, only_if=TaskStatus.QUEUED, events=[created])
    assert repository.get(task.id, owner_id) == task

    started = event("task.started", task)
    assert not repository.update(running, only_if=TaskStatus.FAILED, events=[started])
    assert [event.id for event in audit.list_for_task(task.id)] == [created.id]
    assert repository.update(running, only_if=TaskStatus.QUEUED, events=[started])
    assert repository.get(task.id, owner_id) == running
    assert len(audit.list_for_task(task.id)) == 2


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE app.audit_events SET event_type = 'x'",
        "DELETE FROM app.audit_events",
        "TRUNCATE app.audit_events",
    ],
)
def test_the_database_refuses_to_change_audit_events(app, engine, change):
    task_id = uuid4()
    audit = app.state.repositories.audit
    audit.add(
        new_audit_event("task.created", actor_id=uuid4(), trace_id="t", task_id=task_id, details={})
    )
    with pytest.raises(DBAPIError, match="audit events cannot be changed"), engine.begin() as db:
        db.execute(text(change))
    assert [event.event_type for event in audit.list_for_task(task_id)] == ["task.created"]


def test_events_of_one_task_are_oldest_first(app, alice, create_task, finished):
    task_id = UUID(finished(alice, create_task(alice))["id"])
    stop_background_work(app)  # so that its last event is saved
    audit = app.state.repositories.audit
    audit.add(
        new_audit_event("task.checked", actor_id=None, trace_id="t", task_id=task_id, details={})
    )
    events = [event.event_type for event in audit.list_for_task(task_id)]
    # Saved together, so they can have the same time and any order.
    assert set(events[:2]) == {"task.created", "safety.input_passed"}
    assert events[2:] == [
        "task.started",
        "task.failed",
        "task.checked",
    ]


def make_document(owner_id):
    return Document(
        id=uuid4(),
        owner_id=owner_id,
        filename="a.txt",
        content_type=ContentType.TXT,
        size_bytes=1,
        sha256="0" * 64,
        status=DocumentStatus.UNREAD,
        error=None,
        created_at=utc_now(),
    )


def test_a_file_never_changes_without_its_audit_events(app):
    repos, document = app.state.repositories, make_document(uuid4())
    repos.documents.add(document)
    repos.chunks.replace(document, [ChunkRecord(document.id, 0, "text", [1.0], "m")])
    event = new_audit_event("document.x", actor_id=None, trace_id="t", details={})
    repos.audit.add(event)

    with pytest.raises(DBAPIError):  # an event cannot be saved twice
        repos.documents.set_status(document.id, DocumentStatus.READY, events=[event])
    with pytest.raises(DBAPIError):
        repos.documents.delete(document.id, document.owner_id, events=[event])

    assert repos.documents.get(document.id, document.owner_id) == document
    assert len(repos.chunks.list(document.owner_id, "m", document_id=None)) == 1


def test_different_work_on_the_same_file_at_the_same_moment(app):
    """The database stops one of two transactions that wait for each other. That must not happen."""
    repos, owner_id = app.state.repositories, uuid4()
    files = [make_document(owner_id) for _ in range(12)]
    for document in files:
        repos.documents.add(document)

    def event(name):
        return new_audit_event(name, actor_id=owner_id, trace_id="t", details={})

    def read(document):
        pieces = [ChunkRecord(document.id, n, "text", [1.0], "m") for n in range(5)]
        repos.chunks.replace(document, pieces)
        repos.documents.set_status(document.id, DocumentStatus.READY, events=[event("read")])

    def ask(document):
        task = make_task(owner_id, document_id=document.id)
        try:
            repos.tasks.create(task, str(task.id), events=[event("ask")])
        except IntegrityError:  # the file was deleted first
            return
        running = task.model_copy(update={"status": TaskStatus.RUNNING})
        repos.tasks.update(running, only_if=TaskStatus.QUEUED, events=[event("run")])

    def remove(document):
        repos.documents.delete(document.id, owner_id, events=[event("remove")])

    with ThreadPoolExecutor(max_workers=8) as pool:
        work = [
            pool.submit(action, document)
            for document in files
            for action in (read, ask, ask, remove, ask, read)
        ]
        for done in work:
            done.result(timeout=30)

    assert repos.documents.list(owner_id, after=None, limit=50) == []
    assert repos.chunks.list(owner_id, "m", document_id=None) == []
    numbers = [event.sequence for event in repos.audit.read_chain()]
    assert numbers == list(range(1, len(numbers) + 1))


@pytest.fixture
def approval(engine):
    now = utc_now()
    values = {
        "id": uuid4(),
        "actor_id": uuid4(),
        "task_id": uuid4(),
        "tool_name": "csv_analyzer",
        "status": "APPROVED",
        "requested_at": now - timedelta(minutes=2),
        "expires_at": now + timedelta(minutes=5),
        "decided_at": now - timedelta(minutes=1),
        "decided_by": uuid4(),
    }
    binding = ApprovalBinding.create(
        actor_id=values["actor_id"],
        task_id=values["task_id"],
        tool_name="csv_analyzer",
        arguments={"a": 1},
    )
    values["argument_hash"] = binding.argument_hash

    def add(**changes):
        with engine.begin() as db:
            db.execute(insert(p4_execution_approvals).values(values | changes))
        return values["id"], binding

    return add


def test_an_approval_works_only_once(engine, approval):
    approval_id, binding = approval()
    consumer = PostgresApprovalConsumer(engine)

    with ThreadPoolExecutor(max_workers=8) as pool:
        used = pool.map(lambda _: consumer.consume(approval_id, binding, now=utc_now()), range(16))

    assert list(used).count(True) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "PENDING"},
        {"status": "REJECTED"},
        {"argument_hash": "0" * 64},
        {"tool_name": "other"},
        {"actor_id": uuid4()},
        {"decided_by": None},
        {"expires_at": utc_now() - timedelta(minutes=1)},
    ],
)
def test_a_wrong_approval_does_not_work(engine, approval, changes):
    approval_id, binding = approval(**changes)

    assert not PostgresApprovalConsumer(engine).consume(approval_id, binding, now=utc_now())


def test_migrations_match_the_tables_in_the_code(alembic_config):
    command.check(alembic_config)


def test_migrations_make_the_same_rules_as_the_code(engine):
    """Alembic does not compare checks, defaults and the condition of an index."""
    rules = text("""
        SELECT conrelid::regclass::text || ' ' || conname || ' ' || pg_get_constraintdef(oid)
        FROM pg_constraint WHERE CAST(CAST(connamespace AS regnamespace) AS text) = :schema
        UNION ALL SELECT indexdef FROM pg_indexes WHERE schemaname = :schema
        UNION ALL SELECT concat_ws(' ', table_name, column_name, data_type, is_nullable,
                                   character_maximum_length, column_default)
        FROM information_schema.columns WHERE table_schema = :schema
    """)

    def read(db, schema):
        found = db.scalars(rules, {"schema": schema})
        return {rule.replace(f"{schema}.", "") for rule in found if "alembic_version" not in rule}

    with engine.connect() as db:
        db.execute(text("CREATE SCHEMA from_code"))
        metadata.create_all(db.execution_options(schema_translate_map={SCHEMA: "from_code"}))
        from_code, from_migrations = read(db, "from_code"), read(db, SCHEMA)
        db.rollback()

    assert from_migrations == from_code


def test_old_approvals_survive_the_move(alembic_config, engine):
    command.downgrade(alembic_config, "0010")
    with engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO public.p4_execution_approvals "
                "(id, actor_id, task_id, tool_name, argument_hash, expires_at) "
                "SELECT i, i, i, 'x', 'y', now() + interval '1 hour' FROM gen_random_uuid() i"
            )
        )
    command.upgrade(alembic_config, "head")
    with engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM app.p4_execution_approvals")) == 1


def test_files_added_before_their_status_was_recorded(alembic_config, engine):
    """Files whose text was saved are ready. Nobody knows about the others."""
    command.downgrade(alembic_config, "0005")
    ready, unknown = uuid4(), uuid4()
    with engine.begin() as db:
        for document_id in (ready, unknown):
            db.execute(
                text(
                    "INSERT INTO app.documents "
                    "(id, owner_id, filename, content_type, size_bytes, sha256, created_at) "
                    "VALUES (:id, :id, 'a.txt', 'text/plain', 1, 'x', now())"
                ),
                {"id": document_id},
            )
        db.execute(
            text(
                "INSERT INTO app.chunks "
                "(id, document_id, ordinal, text, embedding_model, embedding) "
                "VALUES (:id, :id, 0, 'a', 'm', '{1}')"
            ),
            {"id": ready},
        )
    command.upgrade(alembic_config, "head")
    with engine.connect() as db:
        rows = db.execute(text("SELECT id, status, error FROM app.documents"))
        assert {tuple(row) for row in rows} == {(ready, "READY", None), (unknown, "UNREAD", None)}


def test_migrations_can_be_undone_and_repeated(alembic_config, engine):
    engine.dispose()
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)
