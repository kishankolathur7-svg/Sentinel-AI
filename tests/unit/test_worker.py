import threading
from datetime import timedelta
from uuid import uuid4

import pytest
from worker.config import WorkerConfig
from worker.queue import InMemoryJobQueue
from worker.runner import AgentWorker

from app.agents import SentinelAgentRunner
from app.core.interfaces import PolicyDecision, PolicyOutcome, ToolCall
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus


class AllowAllPolicy:
    def check(self, call: ToolCall) -> PolicyDecision:
        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="allowed")


def make_task(request: str = "Explain RAG"):
    now = utc_now()
    return Task(
        id=uuid4(),
        owner_id=uuid4(),
        document_id=None,
        request=request,
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id=f"trace-{uuid4().hex[:8]}",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )


def test_worker_config_validation():
    with pytest.raises(ValueError, match="concurrency"):
        WorkerConfig(concurrency=0)
    with pytest.raises(ValueError, match="lease_seconds"):
        WorkerConfig(lease_seconds=-1)
    with pytest.raises(ValueError, match="max_attempts"):
        WorkerConfig(max_attempts=0)


def test_in_memory_queue_atomic_claim_and_lease_requeue():
    queue = InMemoryJobQueue()
    task = make_task()
    queue.enqueue(task)

    first = queue.claim_next(lease_seconds=0.01, max_attempts=2)
    assert first is not None
    assert first.attempts == 1
    assert first.task.status == TaskStatus.RUNNING

    # Immediately trying to claim again must return None while lease is active.
    assert queue.claim_next(lease_seconds=60.0, max_attempts=2) is None

    # Simulate lease expiry by pushing lease_until into the past.
    queue._jobs[first.job_id].lease_until = utc_now() - timedelta(seconds=1)
    second = queue.claim_next(lease_seconds=60.0, max_attempts=2)
    assert second is not None
    assert second.attempts == 2


def test_worker_processes_task_and_handles_shutdown():
    queue = InMemoryJobQueue()
    task = make_task("Explain zero trust")
    queue.enqueue(task)

    runner = SentinelAgentRunner(policy_engine=AllowAllPolicy())
    worker = AgentWorker(
        queue=queue,
        runner=runner,
        config=WorkerConfig(poll_interval_seconds=0.05),
    )

    outcome = worker.process_one()
    assert outcome is not None
    assert outcome["status"] == TaskStatus.SUCCEEDED.value
    assert queue.get_task(task.id).status == TaskStatus.SUCCEEDED
    assert queue.get_task(task.id).completed_at is not None

    worker.stop()
    assert worker.is_stopping is True
    assert worker.run_forever() == 1


def test_worker_retries_unhandled_error_then_fails():
    class ExplodingRunner:
        def execute(self, task, document, cancel_check=None):
            raise RuntimeError("boom")

    queue = InMemoryJobQueue()
    task = make_task("Trigger failure")
    queue.enqueue(task)

    worker = AgentWorker(
        queue=queue,
        runner=ExplodingRunner(),  # type: ignore[arg-type]
        config=WorkerConfig(max_attempts=2, retry_backoff_seconds=0.0),
    )

    first = worker.process_one()
    assert first["status"] == TaskStatus.QUEUED.value
    assert "boom" not in first["error"]["message"]

    second = worker.process_one()
    assert second["status"] == TaskStatus.FAILED.value
    assert queue.get_task(task.id).status == TaskStatus.FAILED


def test_concurrent_workers_never_double_claim():
    queue = InMemoryJobQueue()
    task_ids = []
    for i in range(12):
        task = make_task(f"Task {i}")
        queue.enqueue(task)
        task_ids.append(task.id)

    claimed_ids: list = []
    lock = threading.Lock()

    def claim_loop():
        while True:
            job = queue.claim_next(lease_seconds=60.0, max_attempts=3)
            if job is None:
                return
            with lock:
                claimed_ids.append(job.task.id)

    threads = [threading.Thread(target=claim_loop) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(claimed_ids) == 12
    assert set(claimed_ids) == set(task_ids)


def test_worker_concurrent_execution():
    queue = InMemoryJobQueue()
    for i in range(6):
        queue.enqueue(make_task(f"Explain concept {i}"))

    runner = SentinelAgentRunner(policy_engine=AllowAllPolicy())
    worker = AgentWorker(
        queue=queue,
        runner=runner,
        config=WorkerConfig(concurrency=3, poll_interval_seconds=0.02),
    )

    processed = worker.run_concurrent(max_iterations=10)
    assert processed == 6


def test_worker_renews_lease_heartbeat_during_execution():
    import time

    heartbeats: list = []

    class TrackingQueue(InMemoryJobQueue):
        def heartbeat(self, job_id, *, lease_seconds):
            heartbeats.append(job_id)
            super().heartbeat(job_id, lease_seconds=lease_seconds)

    class SlowRunner:
        def execute(self, task, document, cancel_check=None):
            time.sleep(0.18)
            return {
                "task_id": str(task.id),
                "trace_id": task.trace_id,
                "status": TaskStatus.SUCCEEDED.value,
                "intent": "general_task",
                "is_mock": True,
                "error": None,
            }

    queue = TrackingQueue()
    queue.enqueue(make_task("Slow task"))
    worker = AgentWorker(
        queue=queue,
        runner=SlowRunner(),  # type: ignore[arg-type]
        config=WorkerConfig(lease_seconds=1.0, heartbeat_interval_seconds=0.05),
    )

    outcome = worker.process_one()
    assert outcome["status"] == TaskStatus.SUCCEEDED.value
    assert len(heartbeats) >= 2


def test_postgres_queue_queries_compile_for_postgresql_dialect():
    from sqlalchemy import and_, or_, select, update
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.dialects.postgresql import insert as postgres_insert

    from app.database.tables import checkpoints, jobs, tasks

    dialect = postgresql.dialect()
    now = utc_now()
    task_id = uuid4()

    claim_stmt = (
        select(jobs.c.id, jobs.c.task_id, jobs.c.attempts)
        .where(
            and_(
                jobs.c.attempts < 3,
                or_(
                    and_(jobs.c.state == "QUEUED", jobs.c.available_at <= now),
                    and_(jobs.c.state == "RUNNING", jobs.c.lease_until <= now),
                ),
            )
        )
        .order_by(jobs.c.available_at, jobs.c.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    compiled_claim = str(claim_stmt.compile(dialect=dialect))
    assert "FOR UPDATE SKIP LOCKED" in compiled_claim

    upsert_checkpoint = (
        postgres_insert(checkpoints)
        .values(task_id=task_id, state={"ok": True}, version=1, updated_at=now)
        .on_conflict_do_update(
            index_elements=["task_id"],
            set_={"state": {"ok": True}, "version": 1, "updated_at": now},
        )
    )
    compiled_cp = str(upsert_checkpoint.compile(dialect=dialect))
    assert "ON CONFLICT (task_id) DO UPDATE" in compiled_cp

    complete_task = (
        update(tasks)
        .where(tasks.c.id == task_id)
        .values(status=TaskStatus.SUCCEEDED.value, updated_at=now)
    )
    assert "UPDATE app.tasks" in str(complete_task.compile(dialect=dialect))


def test_benchmark_script_reports_valid_metrics():
    from scripts.benchmark_agent import run_benchmark

    report = run_benchmark(task_count=6, concurrency=2)
    assert report["task_count"] == 6
    assert report["success_rate"] == 1.0
    assert report["worker_processed"] == 6
    assert report["safety_checks"]["default_policy_denied"] is True
    assert report["safety_checks"]["prompt_injection_blocked"] is True


def test_create_worker_wires_make_ai_and_stopping_event(monkeypatch):
    from threading import Event

    from worker import main as worker_main

    from app.core.config import Settings

    monkeypatch.setattr(worker_main, "make_engine", lambda url: object())
    settings = Settings(
        _env_file=None,
        app_env="development",
        dev_auth_enabled=True,
        database_url="postgresql://user:pass@localhost:5432/sentinel",
    )
    config = WorkerConfig(database_url=settings.database_url)
    worker, ai_stopping = worker_main.create_worker(config, settings=settings)

    assert isinstance(worker, AgentWorker)
    assert isinstance(ai_stopping, Event)
    assert worker._runner._llm is not None
    assert worker._runner._embedder is not None
