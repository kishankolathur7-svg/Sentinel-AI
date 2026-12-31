"""Measure the database queries of the API with a lot of data.

It makes a new, temporary database on the server of TEST_DATABASE_URL and deletes it at the end. The
server must be on this computer.

Usage, in the main folder:
    $env:PYTHONPATH = "backend;."
    .venv\\Scripts\\python scripts/benchmark_database.py
    .venv\\Scripts\\python scripts/benchmark_database.py --tasks 20000 --plans
"""

import argparse
import os
import statistics
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, event, text
from sqlalchemy.engine import make_url
from worker.queue import PostgresJobQueue

from app.core.repositories import ListPosition
from app.data.postgres_repositories import (
    PostgresAuditRepository,
    PostgresChunkRepository,
    PostgresDocumentRepository,
    PostgresPeopleRepository,
    PostgresTaskRepository,
)
from app.database.engine import make_engine
from app.schemas.common import utc_now
from app.schemas.task import TaskStatus

BACKEND = Path(__file__).resolve().parents[1] / "backend"
ROUNDS = 7

# The data covers one year. Person number 1 has 20 times more than the others. md5 gives every row
# an id that can be calculated again.
_FILL = """
INSERT INTO app.users (id, email, name, role, created_at, last_login_at)
SELECT md5('user' || n)::uuid, 'person' || n || '@example.com', 'Person ' || n, 'user',
       now() - n * interval '1 hour', now() - (n % 300) * interval '1 day'
FROM generate_series(1, :people) n;

INSERT INTO app.documents
    (id, owner_id, filename, content_type, size_bytes, sha256, status, created_at)
SELECT md5('document' || n)::uuid, md5('user' || owner)::uuid, 'file' || n || '.txt', 'text/plain',
       100, repeat('0', 64), CASE WHEN n % 50 = 0 THEN 'FAILED' ELSE 'READY' END,
       now() - (n::float / :documents) * interval '365 days'
FROM (SELECT n, CASE WHEN n % (:people / 20) = 0 THEN 1 ELSE n % :people + 1 END owner
      FROM generate_series(1, :documents) n) x;

INSERT INTO app.tasks
    (id, owner_id, idempotency_key, document_id, request, status, intent, result, error, is_mock,
     trace_id, created_at, updated_at, completed_at)
SELECT md5('task' || n)::uuid, md5('user' || owner)::uuid, 'key' || n,
       md5('document' || (n % :documents + 1))::uuid, 'What is the average order value by city?',
       CASE WHEN n % 20 = 0 THEN 'FAILED' ELSE 'SUCCEEDED' END, 'csv_analysis',
       jsonb_build_object('answer', repeat('word ', 100), 'model', 'm', 'sources', '[]'::jsonb),
       CASE WHEN n % 20 = 0 THEN '{"code": "AI_UNAVAILABLE", "message": "x", "trace_id": "t",
            "retryable": true}'::jsonb END,
       false, 'trace' || n, made, made, made + interval '3 seconds'
FROM (SELECT n, now() - (n::float / :tasks) * interval '365 days' made,
             CASE WHEN n % (:people / 20) = 0 THEN 1 ELSE n % :people + 1 END owner
      FROM generate_series(1, :tasks) n) x;

INSERT INTO app.jobs (id, task_id, state, attempts, available_at)
SELECT md5('job' || n)::uuid, md5('task' || n)::uuid, 'DONE', 1, now() - interval '1 day'
FROM generate_series(1, :tasks) n;

INSERT INTO app.audit_events
    (id, actor_id, task_id, document_id, event_type, details, trace_id, created_at, previous_hash,
     event_hash, sequence)
SELECT md5('event' || n)::uuid, md5('user' || (n % :people + 1))::uuid,
       md5('task' || (n / 5 + 1))::uuid, NULL,
       CASE WHEN n % 1000 = 0 THEN 'safety.input_blocked' WHEN n % 100 = 4 THEN 'task.failed'
            ELSE (ARRAY['task.created', 'safety.input_passed', 'task.started', 'safety.rag_passed',
                        'task.succeeded'])[n % 5 + 1] END,
       CASE WHEN n % 1000 = 0 THEN '{"violations": ["prompt_injection"]}'::jsonb
            ELSE '{"code": "AI_UNAVAILABLE"}'::jsonb END,
       'trace' || (n / 5 + 1), now() - (1 - n::float / :events) * interval '365 days',
       repeat('a', 64), repeat('b', 64), n
FROM generate_series(1, :events) n;
"""
_FILL_CHUNKS = """
INSERT INTO app.chunks (id, document_id, ordinal, text, embedding_model, embedding)
SELECT gen_random_uuid(), md5('document' || (n / 10 + 1))::uuid, n % 10, repeat('word ', 100), 'm',
       ARRAY(SELECT random() + n * 0 FROM generate_series(1, 768))
FROM generate_series(0, :chunks - 1) n
"""


def main() -> None:
    options = _read_options()
    server = make_url(os.environ["TEST_DATABASE_URL"])
    if server.host not in ("localhost", "127.0.0.1"):
        raise SystemExit("TEST_DATABASE_URL must be on this computer")
    name = f"benchmark_{uuid4().hex[:12]}"
    admin = make_engine(server.render_as_string(hide_password=False))
    _run_alone(admin, f"CREATE DATABASE {name}")
    url = server.set(database=name).render_as_string(hide_password=False)
    engine = make_engine(url)
    try:
        config = Config(BACKEND / "alembic.ini")
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        _fill(engine, options)
        _measure(engine, options)
    finally:
        engine.dispose()
        _run_alone(admin, f"DROP DATABASE {name} WITH (FORCE)")
        admin.dispose()


def _read_options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tasks", type=int, default=200_000)
    parser.add_argument("--people", type=int, default=5_000)
    parser.add_argument("--chunks", type=int, default=20_000)
    parser.add_argument("--plans", action="store_true", help="show how PostgreSQL runs each query")
    options = parser.parse_args()
    options.documents = options.tasks // 4
    options.events = options.tasks * 5
    return options


def _run_alone(engine: Engine, statement: str) -> None:
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        db.execute(text(statement))


def _fill(engine: Engine, options: argparse.Namespace) -> None:
    with engine.begin() as db:
        for statement in (*_FILL.split(";\n"), _FILL_CHUNKS):
            if statement.strip():
                db.execute(text(statement), vars(options))
    _run_alone(engine, "VACUUM ANALYZE")
    print(
        f"{options.people:,} people, {options.documents:,} files, {options.tasks:,} tasks, "
        f"{options.events:,} audit events, {options.chunks:,} pieces of text\n"
    )


def _measure(engine: Engine, options: argparse.Namespace) -> None:
    tasks, documents = PostgresTaskRepository(engine), PostgresDocumentRepository(engine)
    audit, people = PostgresAuditRepository(engine), PostgresPeopleRepository(engine)
    chunks, queue = PostgresChunkRepository(engine), PostgresJobQueue(engine)
    now = utc_now()
    week, year = now - timedelta(days=7), now - timedelta(days=364)
    middle = ListPosition(now - timedelta(days=180), UUID(int=0))
    with engine.connect() as db:
        busy = db.scalar(text("SELECT md5('user1')::uuid"))
        task = db.scalar(text("SELECT md5('task1000')::uuid"))

    def events(**changes):
        nothing = dict.fromkeys(
            ("event_type", "task_id", "search", "created_from", "created_to", "after")
        )
        return audit.list(**nothing | {"limit": 50} | changes)

    everything: dict[str, Callable[[], object]] = {
        "My tasks, first page": lambda: tasks.list(busy, status=None, after=None, limit=20),
        "My tasks, a later page": lambda: tasks.list(busy, status=None, after=middle, limit=20),
        "My failed tasks": lambda: tasks.list(busy, status=TaskStatus.FAILED, after=None, limit=20),
        "One task": lambda: tasks.get(task, busy),
        "My totals": lambda: tasks.summarize(busy),
        "My files": lambda: documents.list(busy, after=None, limit=20),
        "My files by status": lambda: documents.count_own_by_status(busy),
        "Search my files (pieces)": lambda: chunks.search(
            busy, "m", [0.5] * 768, document_id=None, limit=5
        ),
        "Admin: tasks per day, 7 days": lambda: tasks.count_per_day(week, days=7),
        "Admin: tasks by status, 7 days": lambda: tasks.count_by_status(week),
        "Admin: failures, 7 days": lambda: tasks.count_failures(week),
        "Admin: files by status": documents.count_by_status,
        "Admin: people": lambda: people.list(
            reader_id=busy, tasks_since=week, after=None, limit=20
        ),
        "Admin: logins": lambda: people.latest_logins(10),
        "Admin: problems, 7 days": lambda: audit.list_problems(kind=None, since=week, limit=20),
        "Admin: blocked requests, 7 days": lambda: audit.count_blocked_requests(week),
        "Admin: blocked requests, a year": lambda: audit.count_blocked_requests(year),
        "Audit: newest events": events,
        "Audit: a common type": lambda: events(event_type="task.created"),
        "Audit: a rare type": lambda: events(event_type="safety.input_blocked"),
        "Audit: a type without events": lambda: events(event_type="user.role_changed"),
        "Audit: one task": lambda: audit.list_for_task(task),
        "Audit: search a trace id": lambda: events(search="trace1000"),
        "Audit: search an id": lambda: events(search=str(task)),
        "Audit: search, nothing found": lambda: events(search="nothing"),
        "Audit: events without a hash": audit.count_unprotected,
        "Start: tasks left behind": lambda: tasks.list_unfinished(now - timedelta(hours=1)),
        "Worker: make jobs": queue.enqueue_queued_tasks,
        "Worker: look for a job": lambda: queue.claim_next(lease_seconds=60, max_attempts=3),
    }

    print(f"{'Query':<36}{'middle':>10}{'slowest':>10}   (milliseconds, {ROUNDS} rounds)")
    for name, query in everything.items():
        query()  # the first round fills the cache
        times = []
        for _ in range(ROUNDS):
            start = time.perf_counter()
            query()
            times.append((time.perf_counter() - start) * 1000)
        print(f"{name:<36}{statistics.median(times):>10.1f}{max(times):>10.1f}")
        if options.plans:
            _show_plans(engine, query)


def _show_plans(engine: Engine, query: Callable[[], object]) -> None:
    plans = []

    def explain(connection, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith(("SELECT", "WITH")) and "EXPLAIN" not in statement:
            with connection.connection.cursor() as other:
                other.execute(f"EXPLAIN (ANALYZE, BUFFERS OFF) {statement}", parameters)
                plans.extend(row[0] for row in other.fetchall())

    event.listen(engine, "before_cursor_execute", explain)
    try:
        query()
    finally:
        event.remove(engine, "before_cursor_execute", explain)
    print("".join(f"      {line}\n" for line in plans))


if __name__ == "__main__":
    main()
