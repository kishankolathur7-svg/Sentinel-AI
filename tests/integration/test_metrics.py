from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus


@pytest.fixture
def add_task(app):
    """Save a task directly, so that a test can choose its status and times."""

    def _add(owner_id, status, seconds=None, is_mock=False):
        now = utc_now()
        task = Task(
            id=uuid4(),
            owner_id=owner_id,
            document_id=None,
            request="hello",
            status=status,
            intent=None,
            result=None,
            error=None,
            is_mock=is_mock,
            trace_id="t",
            created_at=now,
            updated_at=now,
            completed_at=None if seconds is None else now + timedelta(seconds=seconds),
        )
        app.state.repositories.tasks.create(task, str(task.id))

    return _add


def test_without_tasks_everything_is_zero(client, alice):
    metrics = client.get("metrics", headers=alice).json()

    assert metrics["total_tasks"] == 0
    assert metrics["tasks_by_status"] == {status.value: 0 for status in TaskStatus}
    assert metrics["average_duration_seconds"] is None
    assert metrics["is_mock"] is False


def test_counts_and_average_of_finished_tasks(client, alice, upload, add_task):
    owner_id = UUID(upload(alice).json()["owner_id"])
    add_task(owner_id, TaskStatus.QUEUED, is_mock=True)
    add_task(owner_id, TaskStatus.SUCCEEDED, seconds=10)
    add_task(owner_id, TaskStatus.FAILED, seconds=20)

    metrics = client.get("metrics", headers=alice).json()

    assert metrics["total_tasks"] == 3
    assert metrics["tasks_by_status"]["QUEUED"] == 1
    assert metrics["tasks_by_status"]["SUCCEEDED"] == 1
    assert metrics["average_duration_seconds"] == pytest.approx(15)
    assert metrics["is_mock"] is True


def test_other_peoples_tasks_are_not_counted(client, alice, bob, create_task):
    create_task(bob)

    assert client.get("metrics", headers=alice).json()["total_tasks"] == 0


def test_login_is_required(client, assert_error):
    assert_error(client.get("metrics"), 401, "AUTH_TOKEN_MISSING")
