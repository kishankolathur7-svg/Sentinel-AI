from concurrent.futures import ThreadPoolExecutor
from threading import Timer
from uuid import uuid4

from app.core.memory_repositories import (
    InMemoryAuditRepository,
    InMemoryTaskRepository,
    LocalFileStorage,
)
from app.core.repositories import ListPosition
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus


def make_task(owner_id, created_at=None):
    now = created_at or utc_now()
    return Task(
        id=uuid4(),
        owner_id=owner_id,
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


def test_identical_calls_at_the_same_moment_create_one_task():
    repository, owner_id = InMemoryTaskRepository(InMemoryAuditRepository()), uuid4()
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(
            pool.map(lambda _: repository.create(make_task(owner_id), "key"), range(200))
        )
    assert len({task.id for task, _ in results}) == 1
    assert [was_created for _, was_created in results].count(True) == 1


def test_paging_works_when_tasks_have_the_same_time():
    repository, owner_id, now = (
        InMemoryTaskRepository(InMemoryAuditRepository()),
        uuid4(),
        utc_now(),
    )
    ids = {repository.create(make_task(owner_id, now), str(i))[0].id for i in range(4)}
    first = repository.list(owner_id, status=None, after=None, limit=2)
    after = ListPosition(first[-1].created_at, first[-1].id)
    second = repository.list(owner_id, status=None, after=after, limit=2)
    assert {task.id for task in first + second} == ids


def test_a_file_that_is_being_read_is_deleted_a_moment_later(tmp_path):
    """Windows refuses to delete a file that is open."""
    files, document_id = LocalFileStorage(tmp_path), uuid4()
    files.save(document_id, b"hello")
    with (tmp_path / str(document_id)).open("rb") as reading:
        Timer(0.2, reading.close).start()
        files.delete(document_id)
    assert list(tmp_path.iterdir()) == []
    files.delete(document_id)  # already gone
