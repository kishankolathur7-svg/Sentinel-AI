"""Rules the database itself enforces on tables that no code uses yet."""

from uuid import uuid4

import pytest
from sqlalchemy import insert, inspect
from sqlalchemy.exc import IntegrityError

from app.data.postgres_repositories import PostgresTaskRepository
from app.database.engine import make_engine
from app.database.tables import SCHEMA, metadata
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus


@pytest.fixture
def engine(postgres_url):
    engine = make_engine(postgres_url)
    yield engine
    engine.dispose()


@pytest.fixture
def add(engine):
    def _add(table, **values):
        with engine.begin() as db:
            db.execute(insert(metadata.tables[f"{SCHEMA}.{table}"]).values(**values))

    return _add


@pytest.fixture
def task_id(engine):
    now = utc_now()
    task = Task(
        id=uuid4(),
        owner_id=uuid4(),
        document_id=None,
        request="hello",
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="t",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )
    PostgresTaskRepository(engine).create(task, "key")
    return task.id


def make_step(task_id, **changes):
    values = {
        "id": uuid4(),
        "task_id": task_id,
        "ordinal": 1,
        "tool": "profile_csv",
        "arguments": {},
        "input_hash": "h",
        "status": "PENDING",
        "attempt": 1,
    }
    return values | changes


def make_approval(task_id, step_id, **changes):
    values = {
        "id": uuid4(),
        "task_id": task_id,
        "step_id": step_id,
        "tool_name": "profile_csv",
        "tool_arguments": {},
        "input_hash": "h",
        "reason": "Needs a person",
        "status": "PENDING",
        "requested_at": utc_now(),
    }
    return values | changes


def test_no_table_is_public(engine):
    """Supabase can publish the schema `public` through its own web API."""
    assert inspect(engine).get_table_names(schema="public") == []


def test_every_table_exists(engine):
    assert set(inspect(engine).get_table_names(schema=SCHEMA)) == {
        "admins",
        "alembic_version",
        "auditors",
        "approvals",
        "artifacts",
        "audit_checkpoints",
        "audit_events",
        "checkpoints",
        "chunks",
        "documents",
        "jobs",
        "p4_execution_approvals",
        "task_steps",
        "tasks",
        "users",
    }


def test_a_user_must_have_a_known_role(add):
    add("users", id=uuid4(), role="auditor", created_at=utc_now())
    with pytest.raises(IntegrityError):
        add("users", id=uuid4(), role="superuser", created_at=utc_now())


def test_a_task_has_only_one_job(add, task_id):
    job = {"task_id": task_id, "state": "QUEUED", "attempts": 0, "available_at": utc_now()}
    add("jobs", id=uuid4(), **job)
    with pytest.raises(IntegrityError):
        add("jobs", id=uuid4(), **job)


def test_two_steps_cannot_have_the_same_place(add, task_id):
    add("task_steps", **make_step(task_id))
    with pytest.raises(IntegrityError):
        add("task_steps", **make_step(task_id))


def test_an_approval_needs_a_known_status(add, task_id):
    step = make_step(task_id)
    add("task_steps", **step)
    add("approvals", **make_approval(task_id, step["id"]))
    with pytest.raises(IntegrityError):
        add("approvals", **make_approval(task_id, step["id"], status="MAYBE"))


def test_an_approval_needs_a_real_step(add, task_id):
    with pytest.raises(IntegrityError):
        add("approvals", **make_approval(task_id, uuid4()))
