# worker

**Owner:** P5

**What goes here:** The executable background worker process that claims queued tasks, executes them with `SentinelAgentRunner`, and persists results and checkpoints.

## Modules

- `config.py`: `WorkerConfig` (validated environment-based configuration).
- `queue.py`: `JobQueue` protocol, thread-safe `InMemoryJobQueue`, `InMemoryCheckpointStore`, atomic PostgreSQL `PostgresJobQueue` (`FOR UPDATE SKIP LOCKED` on `app.jobs` / `app.tasks`), and `PostgresCheckpointStore` (`app.checkpoints`).
- `runner.py`: `AgentWorker` supporting single-task execution, continuous polling, bounded concurrency (`ThreadPoolExecutor`), retry with exponential backoff, cancellation checks, and graceful SIGINT/SIGTERM shutdown.
- `main.py`: Executable entry point (`python -m worker.main`).
- `Dockerfile`: Container definition for running the worker as a non-root user.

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
