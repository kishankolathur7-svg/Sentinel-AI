"""Runs tasks inside the API, a few at a time. A simple stand-in until P5's worker is ready."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from app.core.audit import new_audit_event
from app.core.interfaces import AgentRunner
from app.core.repositories import Repositories
from app.schemas.common import utc_now
from app.schemas.error import ErrorDetail
from app.schemas.task import Task, TaskStatus
from app.services.ai import interrupted
from app.services.errors import WorkError

logger = logging.getLogger("sentinel")

# After this long without news, the server that ran a task must have stopped.
ABANDONED_AFTER = timedelta(hours=1)


class TaskRunner:
    def __init__(self, repositories: Repositories, agent: AgentRunner) -> None:
        self._repos = repositories
        self._agent = agent
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="run-task")

    def start(self, task: Task) -> None:
        self._pool.submit(self._run, task)

    def clean_up(self) -> None:
        """Tasks that a stopped server left behind would otherwise say "Running" for ever."""
        self._pool.submit(self._fail_abandoned_tasks)

    def stop(self) -> None:
        self._pool.shutdown()

    def _run(self, task: Task) -> None:
        try:
            running = self._change(task, TaskStatus.RUNNING)
            if running:
                self._finish(running)
        except Exception:
            logger.exception("Running a task failed, trace_id=%s", task.trace_id)

    def _finish(self, task: Task) -> None:
        try:
            document = (
                self._repos.documents.get(task.document_id, owner_id=task.owner_id)
                if task.document_id
                else None
            )
            result = self._agent.run(task, document)
        except WorkError as exc:
            self._fail(task, exc)
        except Exception:
            logger.exception("The agent crashed, trace_id=%s", task.trace_id)
            self._fail(task, WorkError("INTERNAL_ERROR", "Something went wrong on the server"))
        else:
            self._change(task, TaskStatus.SUCCEEDED, result=result)

    def _fail(self, task: Task, reason: WorkError) -> None:
        error = ErrorDetail(
            code=reason.code,
            message=reason.message,
            trace_id=task.trace_id,
            retryable=reason.retryable,
        )
        self._change(task, TaskStatus.FAILED, error=error)

    def _change(
        self,
        task: Task,
        status: TaskStatus,
        *,
        result: dict[str, Any] | None = None,
        error: ErrorDetail | None = None,
    ) -> Task | None:
        """Returns None when someone else changed the status first."""
        now = utc_now()
        changed = task.model_copy(
            update={
                "status": status,
                "result": result,
                "error": error,
                "updated_at": now,
                "completed_at": None if status == TaskStatus.RUNNING else now,
            }
        )
        if not self._repos.tasks.update(changed, only_if=task.status):
            return None
        names = {TaskStatus.RUNNING: "task.started", TaskStatus.SUCCEEDED: "task.succeeded"}
        self._repos.audit.add(
            new_audit_event(
                names.get(status, "task.failed"),
                actor_id=None,
                trace_id=task.trace_id,
                task_id=task.id,
                document_id=task.document_id,
                details={"status": status.value} | ({"code": error.code} if error else {}),
            )
        )
        return changed

    def _fail_abandoned_tasks(self) -> None:
        try:
            for task in self._repos.tasks.list_unfinished(utc_now() - ABANDONED_AFTER):
                self._fail(task, interrupted())
        except Exception:
            logger.exception("Cleaning up old tasks failed")
