"""The queue of the worker, in memory and in the real database: nothing stuck, nothing twice."""

import random
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import update
from worker.config import WorkerConfig
from worker.queue import InMemoryJobQueue, PostgresJobQueue
from worker.runner import AgentWorker

from app.database.tables import tasks
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus

OWNER = uuid4()
SHORT = 0.05  # seconds
LONG = 60.0


class Queue:
    """The queue, and what a test needs around it."""

    def __init__(self, app):
        self.engine = app.state.engine
        self.repo = app.state.repositories.tasks
        self.jobs = PostgresJobQueue(self.engine) if self.engine else InMemoryJobQueue()

    def add(self):
        now = utc_now()
        task = Task(
            id=uuid4(),
            owner_id=OWNER,
            document_id=None,
            request="hello",
            status=TaskStatus.QUEUED,
            intent=None,
            result=None,
            error=None,
            is_mock=False,
            trace_id="t",
            created_at=now,
            updated_at=now,
            completed_at=None,
        )
        if self.engine:
            self.repo.create(task, str(task.id))
            self.jobs.enqueue_queued_tasks()
        else:
            self.jobs.enqueue(task)
        return task

    def get(self, task):
        return self.repo.get(task.id, OWNER) if self.engine else self.jobs.get_task(task.id)

    def set_status(self, task, status):
        """What the API or a person does in the meantime."""
        if self.engine:
            with self.engine.begin() as db:
                db.execute(update(tasks).where(tasks.c.id == task.id).values(status=status))
        else:
            self.jobs._tasks[task.id] = self.get(task).model_copy(update={"status": status})

    def claim(self, lease=LONG, max_attempts=3):
        return self.jobs.claim_next(lease_seconds=lease, max_attempts=max_attempts)

    def claim_and_crash(self, **options):
        job = self.claim(lease=SHORT, **options)
        time.sleep(SHORT * 2)
        return job

    def finish(self, job, status=TaskStatus.SUCCEEDED, answer="ok"):
        return self.jobs.complete(
            job.job_id,
            job.task.id,
            attempt=job.attempts,
            status=status,
            result={"answer": answer},
            error=None,
        )

    def retry(self, job, delay=0.0):
        return self.jobs.retry_later(
            job.job_id, job.task.id, attempt=job.attempts, delay_seconds=delay
        )


@pytest.fixture
def queue(app):
    return Queue(app)


# --- Nothing gets stuck ---


def test_another_worker_takes_over_after_a_crash(queue):
    task = queue.add()
    queue.claim_and_crash()

    job = queue.claim()
    assert (job.task.id, job.attempts) == (task.id, 2)
    assert queue.finish(job)
    assert queue.get(task).status == TaskStatus.SUCCEEDED


def test_a_task_that_stops_every_worker_fails_in_the_end(queue):
    task = queue.add()
    for _ in range(2):
        assert queue.claim_and_crash(max_attempts=2)

    assert queue.claim(max_attempts=2) is None

    failed = queue.get(task)
    assert failed.status == TaskStatus.FAILED
    error = failed.error if isinstance(failed.error, dict) else failed.error.model_dump()
    assert (error["code"], error["retryable"]) == ("WORKER_LOST", True)
    assert failed.completed_at is not None


def test_a_job_that_cannot_run_does_not_hold_up_the_next_one(queue):
    finished, waiting = queue.add(), queue.add()
    queue.set_status(finished, TaskStatus.SUCCEEDED)

    assert queue.claim().task.id == waiting.id
    assert queue.claim() is None


def test_a_heartbeat_keeps_the_job(queue):
    queue.add()
    job = queue.claim(lease=SHORT)
    assert queue.jobs.heartbeat(job.job_id, attempt=job.attempts, lease_seconds=LONG)
    time.sleep(SHORT * 2)

    assert queue.claim() is None


def test_a_retry_waits_for_its_time(queue):
    queue.add()
    assert queue.retry(queue.claim(), delay=0.2)

    assert queue.claim() is None
    time.sleep(0.3)
    assert queue.claim().attempts == 2


# --- Nothing runs twice ---


def test_an_old_worker_cannot_change_the_job_of_a_new_one(queue):
    task = queue.add()
    old = queue.claim_and_crash()
    new = queue.claim()

    assert not queue.jobs.heartbeat(old.job_id, attempt=old.attempts, lease_seconds=LONG)
    assert not queue.retry(old)
    assert not queue.finish(old, TaskStatus.FAILED, "old")
    assert queue.get(task).status == TaskStatus.RUNNING

    assert queue.finish(new, answer="new")
    assert not queue.finish(old, TaskStatus.FAILED, "old")
    assert queue.get(task).status == TaskStatus.SUCCEEDED
    assert queue.get(task).result == {"answer": "new"}


def test_a_slow_worker_may_finish_while_nobody_else_has_the_job(queue):
    task = queue.add()
    slow = queue.claim_and_crash()

    assert queue.finish(slow)
    assert queue.get(task).status == TaskStatus.SUCCEEDED
    assert queue.claim() is None


def test_an_answer_is_saved_only_once(queue):
    queue.add()
    job = queue.claim()

    assert queue.finish(job)
    assert not queue.finish(job)


@pytest.mark.parametrize(
    "status", [TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED, TaskStatus.RUNNING]
)
def test_a_task_that_the_api_runs_or_finished_is_left_alone(queue, status):
    task = queue.add()
    queue.set_status(task, status)

    assert queue.claim() is None
    assert queue.get(task).status == status


def test_an_answer_does_not_replace_a_finished_task(queue):
    task = queue.add()
    job = queue.claim()
    queue.set_status(task, TaskStatus.FAILED)  # for example the clean-up of the API

    assert not queue.finish(job)
    assert queue.get(task).status == TaskStatus.FAILED


# --- Cancelling ---


def test_a_task_that_was_cancelled_while_waiting_never_starts(queue):
    task = queue.add()
    queue.set_status(task, TaskStatus.CANCEL_REQUESTED)

    assert queue.claim() is None
    assert queue.get(task).status == TaskStatus.CANCELLED


@pytest.mark.parametrize("ending", ["crash", "retry"])
def test_cancelling_is_not_forgotten(queue, ending):
    task = queue.add()
    job = queue.claim(lease=SHORT)
    queue.set_status(task, TaskStatus.CANCEL_REQUESTED)
    if ending == "retry":
        assert queue.retry(job)
    time.sleep(SHORT * 2)

    assert queue.claim() is None
    assert queue.get(task).status == TaskStatus.CANCELLED


# --- Many at the same time ---


def test_many_workers_never_get_the_same_job(queue):
    expected = {queue.add().id for _ in range(40)}

    def work(_):
        found = []
        while job := queue.claim():
            found.append(job.task.id)
        return found

    with ThreadPoolExecutor(max_workers=8) as pool:
        claimed = [task_id for found in pool.map(work, range(8)) for task_id in found]

    assert len(claimed) == 40
    assert set(claimed) == expected


def test_every_task_ends_once_even_when_workers_crash(queue):
    added = [queue.add() for _ in range(30)]
    saved = Counter()
    lock = threading.Lock()
    stop_at = time.monotonic() + 20

    def work(seed):
        luck = random.Random(seed)  # noqa: S311
        while time.monotonic() < stop_at:
            job = queue.claim(lease=SHORT, max_attempts=50)
            if job is None:
                if all(queue.get(task).status == TaskStatus.SUCCEEDED for task in added):
                    return
                time.sleep(0.01)
                continue
            chance = luck.random()
            if chance < 0.3:
                continue  # crash: never heard of again
            if chance < 0.6:
                time.sleep(SHORT * 1.5)  # too slow: another worker may have it by now
            if queue.finish(job):
                with lock:
                    saved[job.task.id] += 1

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(work, range(6)))

    assert saved == dict.fromkeys((task.id for task in added), 1)


@pytest.mark.parametrize("database_url", ["postgres"], indirect=True)
def test_the_api_and_the_worker_never_start_the_same_task(queue):
    added = [queue.add() for _ in range(40)]

    def api():
        started = []
        for task in added:
            running = task.model_copy(update={"status": TaskStatus.RUNNING})
            if queue.repo.update(running, only_if=TaskStatus.QUEUED):
                started.append(task.id)
        return started

    def worker():
        started = []
        while job := queue.claim():
            started.append(job.task.id)
        return started

    with ThreadPoolExecutor(max_workers=3) as pool:
        runs = [pool.submit(api), pool.submit(worker), pool.submit(worker)]
        started = [task_id for run in runs for task_id in run.result()]

    assert Counter(started) == Counter(task.id for task in added)


@pytest.mark.parametrize("database_url", ["postgres"], indirect=True)
def test_a_task_gets_one_job(queue):
    queue.add()

    assert queue.jobs.enqueue_queued_tasks() == 0


# --- The worker itself ---


def test_a_worker_stops_when_another_one_has_its_job(queue):
    task = queue.add()
    asked_to_stop = threading.Event()

    class StuckRunner:
        def execute(self, task, document, cancel_check=None):
            # Meanwhile the lease ends and another worker takes the job.
            time.sleep(SHORT * 2)
            other = queue.claim()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not cancel_check(task.id):
                time.sleep(0.01)
            if cancel_check(task.id):
                asked_to_stop.set()
            assert queue.finish(other, answer="new")
            return {"status": "FAILED", "error": None, "intent": None}

    # The first heartbeat comes after the lease has ended.
    config = WorkerConfig(lease_seconds=SHORT, heartbeat_interval_seconds=SHORT * 4)
    AgentWorker(queue=queue.jobs, runner=StuckRunner(), config=config).process_one()

    assert asked_to_stop.is_set()
    assert queue.get(task).result == {"answer": "new"}
