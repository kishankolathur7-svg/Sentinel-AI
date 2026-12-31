"""AgentWorker runtime loop, concurrency, retry/backoff, and graceful shutdown."""

import logging
import signal
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from app.agents.executor import SentinelAgentRunner
from app.schemas.error import ErrorDetail
from app.schemas.task import TaskStatus
from worker.config import WorkerConfig
from worker.queue import ClaimedJob, JobQueue

logger = logging.getLogger("sentinel.worker")


def _safe_worker_error(code: str, message: str, trace_id: str, *, retryable: bool) -> dict:
    return ErrorDetail(
        code=code,
        message=message,
        trace_id=trace_id,
        retryable=retryable,
    ).model_dump(mode="json")


class AgentWorker:
    """Poll a ``JobQueue``, execute tasks with ``SentinelAgentRunner``, and persist outcomes."""

    def __init__(
        self,
        *,
        queue: JobQueue,
        runner: SentinelAgentRunner,
        config: WorkerConfig | None = None,
    ) -> None:
        self._queue = queue
        self._runner = runner
        self._config = config or WorkerConfig()
        self._stop_event = threading.Event()
        self._processed_count = 0
        self._lock = threading.Lock()

    @property
    def is_stopping(self) -> bool:
        return self._stop_event.is_set()

    @property
    def processed_count(self) -> int:
        with self._lock:
            return self._processed_count

    def stop(self) -> None:
        """Signal the worker loop to stop cleanly after active tasks finish."""
        self._stop_event.set()

    def install_signal_handlers(self) -> None:
        """Register SIGINT/SIGTERM handlers for graceful shutdown."""

        def _handle(signum: int, frame: Any) -> None:
            logger.info("Shutdown signal %s received; draining active jobs.", signum)
            self.stop()

        for sig_name in ("SIGINT", "SIGTERM"):
            sig = getattr(signal, sig_name, None)
            if sig is not None:
                signal.signal(sig, _handle)

    def process_one(self) -> dict[str, Any] | None:
        """Claim and execute at most one job. Returns the runner output or None if idle."""
        claimed = self._queue.claim_next(
            lease_seconds=self._config.lease_seconds,
            max_attempts=self._config.max_attempts,
        )
        if claimed is None:
            return None

        return self._execute_claimed(claimed)

    def _start_heartbeat(
        self,
        claimed: ClaimedJob,
        stop_event: threading.Event,
        lost_event: threading.Event,
    ) -> threading.Thread:
        """Renew a job's lease periodically while the task is actively running.

        Sets ``lost_event`` when another worker has the job, so that this one can stop.
        """
        interval = self._config.effective_heartbeat_interval_seconds

        def _beat() -> None:
            while not stop_event.wait(interval):
                try:
                    if not self._queue.heartbeat(
                        claimed.job_id,
                        attempt=claimed.attempts,
                        lease_seconds=self._config.lease_seconds,
                    ):
                        lost_event.set()
                        return
                except Exception:
                    logger.warning(
                        "Failed to renew lease heartbeat for job=%s task=%s",
                        claimed.job_id,
                        claimed.task.id,
                        exc_info=True,
                    )

        thread = threading.Thread(
            target=_beat,
            name=f"heartbeat-{claimed.job_id}",
            daemon=True,
        )
        thread.start()
        return thread

    def _execute_claimed(self, claimed: ClaimedJob) -> dict[str, Any]:
        task = claimed.task
        logger.info(
            "Processing job=%s task=%s trace=%s attempt=%d",
            claimed.job_id,
            task.id,
            task.trace_id,
            claimed.attempts,
        )
        heartbeat_stop = threading.Event()
        lost = threading.Event()
        heartbeat_thread = self._start_heartbeat(claimed, heartbeat_stop, lost)
        try:
            outcome = self._runner.execute(
                task,
                claimed.document,
                cancel_check=lambda task_id: (
                    lost.is_set() or self._queue.is_cancel_requested(task_id)
                ),
            )
        except Exception:
            logger.exception("Unhandled worker error for task=%s trace=%s", task.id, task.trace_id)
            error_dict = _safe_worker_error(
                "WORKER_ERROR",
                "Worker encountered an unexpected error while processing the task.",
                task.trace_id,
                retryable=claimed.attempts < self._config.max_attempts,
            )
            if claimed.attempts < self._config.max_attempts:
                delay = self._config.retry_backoff_seconds * (2 ** (claimed.attempts - 1))
                saved = self._queue.retry_later(
                    claimed.job_id,
                    task.id,
                    attempt=claimed.attempts,
                    delay_seconds=delay,
                    error=error_dict,
                )
            else:
                saved = self._queue.complete(
                    claimed.job_id,
                    task.id,
                    attempt=claimed.attempts,
                    status=TaskStatus.FAILED,
                    result=None,
                    error=error_dict,
                    is_mock=False,
                )
            self._count(claimed, saved)
            return {
                "task_id": str(task.id),
                "trace_id": task.trace_id,
                "status": (
                    TaskStatus.QUEUED.value
                    if claimed.attempts < self._config.max_attempts
                    else TaskStatus.FAILED.value
                ),
                "error": error_dict,
            }
        finally:
            heartbeat_stop.set()
            heartbeat_thread.join(timeout=1.0)

        status = TaskStatus(outcome["status"])
        error = outcome.get("error")
        should_retry = (
            status == TaskStatus.FAILED
            and isinstance(error, dict)
            and bool(error.get("retryable"))
            and claimed.attempts < self._config.max_attempts
        )
        if should_retry:
            delay = self._config.retry_backoff_seconds * (2 ** (claimed.attempts - 1))
            saved = self._queue.retry_later(
                claimed.job_id,
                task.id,
                attempt=claimed.attempts,
                delay_seconds=delay,
                error=error,
            )
        else:
            saved = self._queue.complete(
                claimed.job_id,
                task.id,
                attempt=claimed.attempts,
                status=status,
                result=outcome if status == TaskStatus.SUCCEEDED else None,
                error=error,
                intent=outcome.get("intent"),
                is_mock=bool(outcome.get("is_mock", True)),
            )

        self._count(claimed, saved)
        return outcome

    def _count(self, claimed: ClaimedJob, saved: bool) -> None:
        if not saved:
            logger.warning(
                "Outcome not saved, because job=%s task=%s is finished or has another worker.",
                claimed.job_id,
                claimed.task.id,
            )
        with self._lock:
            self._processed_count += 1

    def run_forever(self, *, max_iterations: int | None = None) -> int:
        """Continuously poll the queue until stopped or ``max_iterations`` completes."""
        iterations = 0
        if self._config.concurrency == 1:
            while not self._stop_event.is_set():
                if max_iterations is not None and iterations >= max_iterations:
                    break
                result = self.process_one()
                iterations += 1
                if result is None:
                    self._stop_event.wait(self._config.poll_interval_seconds)
            return self.processed_count

        return self.run_concurrent(max_iterations=max_iterations)

    def run_concurrent(self, *, max_iterations: int | None = None) -> int:
        """Execute up to ``config.concurrency`` claimed jobs in parallel threads."""
        active: set[Future[dict[str, Any]]] = set()
        iterations = 0
        with ThreadPoolExecutor(max_workers=self._config.concurrency) as pool:
            try:
                while not self._stop_event.is_set():
                    if max_iterations is not None and iterations >= max_iterations:
                        break
                    active = {fut for fut in active if not fut.done()}
                    if len(active) < self._config.concurrency:
                        claimed = self._queue.claim_next(
                            lease_seconds=self._config.lease_seconds,
                            max_attempts=self._config.max_attempts,
                        )
                        iterations += 1
                        if claimed is not None:
                            active.add(pool.submit(self._execute_claimed, claimed))
                            continue
                    time.sleep(min(self._config.poll_interval_seconds, 0.1))
            finally:
                for future in active:
                    future.result(timeout=self._config.shutdown_timeout_seconds)
        return self.processed_count
