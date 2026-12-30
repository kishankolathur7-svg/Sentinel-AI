"""Things only a real database can prove. Skipped unless TEST_DATABASE_URL is set."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api.dependencies import new_audit_event
from app.core.config import Settings
from app.data.postgres_repositories import PostgresTaskRepository
from app.main import create_app
from app.schemas.common import utc_now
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


def test_data_is_still_there_after_a_restart(client, settings, alice, login, upload, create_task):
    document = upload(alice).json()
    task = create_task(alice, document_id=document["id"]).json()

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
        "task.created",
        "safety.input_passed",
    }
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


def test_events_of_one_task_are_oldest_first(app, client, alice, create_task):
    task_id = UUID(create_task(alice).json()["id"])
    audit = app.state.repositories.audit
    audit.add(
        new_audit_event("task.started", actor_id=None, trace_id="t", task_id=task_id, details={})
    )
    events = audit.list_for_task(task_id)
    assert [event.event_type for event in events] == [
        "task.created",
        "safety.input_passed",
        "task.started",
    ]


def test_migrations_match_the_tables_in_the_code(alembic_config):
    command.check(alembic_config)


def test_migrations_can_be_undone_and_repeated(alembic_config, engine):
    engine.dispose()
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)
