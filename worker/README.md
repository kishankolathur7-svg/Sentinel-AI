# worker

**Owner:** P5

**What goes here:** The executable background worker process that claims queued tasks, executes them with `SentinelAgentRunner`, and persists results and checkpoints.

## Modules

- `config.py`: `WorkerConfig` (validated environment-based configuration).
- `queue.py`: `JobQueue` protocol, thread-safe `InMemoryJobQueue`, `InMemoryCheckpointStore`, atomic PostgreSQL `PostgresJobQueue` (`FOR UPDATE SKIP LOCKED` on `app.jobs` / `app.tasks`), and `PostgresCheckpointStore` (`app.checkpoints`).
- `runner.py`: `AgentWorker` supporting single-task execution, continuous polling, bounded concurrency (`ThreadPoolExecutor`), retry with exponential backoff, cancellation checks, and graceful SIGINT/SIGTERM shutdown.
- `main.py`: Executable entry point (`python -m worker.main`).
- `Dockerfile`: Container definition for running the worker as a non-root user.

## How the queue stays safe

| Problem | What the queue does |
| --- | --- |
| Two workers ask for a job at the same moment | The database locks the job, and the other worker gets the next one |
| A worker dies | Its lease ends, and another worker takes the job |
| A task stops every worker that tries it | After `WORKER_MAX_ATTEMPTS` it becomes `FAILED` with `WORKER_LOST` |
| A slow worker answers after another one took over | Every claim has its own `attempt` number. Only the newest one can save |
| The API already runs or finished the task | The worker leaves it alone |
| The task was cancelled | It becomes `CANCELLED`, also after a crash or during a retry |

A task can still *start* more than once, for example after a crash. Only its *answer* is saved once.
So a tool that changes something outside our database must be safe to repeat.

All times come from the clock of the database, because the clocks of two computers can differ.

**Not connected yet:**

- Nothing calls `enqueue_queued_tasks()`. The API runs all tasks itself (`TaskRunner`), and this
  worker still denies every tool. When P5 connects the policy engine, P1 and P5 must decide which of
  the two runs the tasks.
- `RuntimeGuard` is not connected. It would also stop every file with an email address or more than
  20,000 characters (see `backend/app/data/README.md`).

The worker reads the uploaded files from `ARTIFACT_ROOT`, so it needs the same folder as the API.
`tests/e2e/test_data_pipeline.py` tests the whole way from the upload to the answer of the worker.

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | *(required)* | PostgreSQL connection URL |
| `ARTIFACT_ROOT` | `./uploads` | Shared uploads directory |
| `WORKER_POLL_INTERVAL_SECONDS` | `1.0` | Idle polling delay |
| `WORKER_LEASE_SECONDS` | `60.0` | Atomic job claim lease duration |
| `WORKER_HEARTBEAT_INTERVAL_SECONDS` | `lease / 3` | Periodic lease renewal interval while a task runs |
| `WORKER_CONCURRENCY` | `1` | Parallel worker threads |
| `WORKER_MAX_ATTEMPTS` | `3` | Max attempts before terminal `FAILED` |
| `WORKER_RETRY_BACKOFF_SECONDS` | `5.0` | Base exponential backoff delay |
| `WORKER_EXECUTION_DEADLINE_SECONDS` | `60.0` | Per-task execution deadline |
| `WORKER_SHUTDOWN_TIMEOUT_SECONDS` | `30.0` | Graceful drain timeout |
| `WORKER_MAX_STEPS` | `20` | Max agent steps per task |

## Running Locally

```bash
PYTHONPATH=.:backend python -m worker.main
```

## Docker Compose Snippet (for P1 coordination)

```yaml
  worker:
    build:
      context: .
      dockerfile: worker/Dockerfile
    env_file: .env
    environment:
      <<: *database
      ARTIFACT_ROOT: /srv/uploads
    volumes:
      - uploads:/srv/uploads
    depends_on:
      migrate:
        condition: service_completed_successfully
```
