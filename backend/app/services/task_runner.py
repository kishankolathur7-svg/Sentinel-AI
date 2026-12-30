"""Runs tasks inside the API, a few at a time. A simple stand-in until P5's worker is ready."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from pydantic import ValidationError

from app.core.audit import new_audit_event
from app.core.interfaces import AgentRunner, OutputEvaluator
from app.core.repositories import Repositories
from app.schemas.audit import AuditEvent
from app.schemas.common import utc_now
from app.schemas.error import ErrorDetail
from app.schemas.task import Task, TaskAnswer, TaskStatus
from app.services.ai import interrupted
from app.services.errors import SERVER_PROBLEM, WorkError, file_deleted

logger = logging.getLogger("sentinel")

# After this long without news, the server that ran a task must have stopped.
ABANDONED_AFTER = timedelta(hours=1)


class TaskRunner:
    def __init__(
        self, repositories: Repositories, agent: AgentRunner, evaluator: OutputEvaluator
    ) -> None:
        self._repos = repositories
        self._agent = agent
        self._evaluator = evaluator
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
            if task.document_id and document is None:
                raise file_deleted()  # without this, it would use the person's other files
            result = self._agent.run(task, document)
            verdict = self._evaluator.evaluate(task, _written_by_the_ai(result))
        except WorkError as exc:
            self._fail(task, exc)
        except Exception:
            logger.exception("The agent crashed, trace_id=%s", task.trace_id)
            self._fail(task, WorkError("INTERNAL_ERROR", SERVER_PROBLEM))
        else:
            if verdict.passed:
                self._change(task, TaskStatus.SUCCEEDED, result=result)
            else:
                self._block(task, verdict.reasons)

    def _block(self, task: Task, reasons: list[str]) -> None:
        """Only auditors learn which rule matched, and nobody gets to see the answer."""
        blocked = self._event(task, "safety.output_blocked", {"violations": reasons})
        reason = WorkError(
            "OUTPUT_BLOCKED",
            "A safety check stopped this answer, because it may contain private details such as "
            "email addresses, phone numbers or card numbers. Ask for a summary or a total instead.",
        )
        self._fail(task, reason, blocked)

    def _fail(self, task: Task, reason: WorkError, *events: AuditEvent) -> None:
        error = ErrorDetail(
            code=reason.code,
            message=reason.message,
            trace_id=task.trace_id,
            retryable=reason.retryable,
        )
        self._change(task, TaskStatus.FAILED, *events, error=error)

    def _change(
        self,
        task: Task,
        status: TaskStatus,
        *events: AuditEvent,
        result: dict[str, Any] | None = None,
        error: ErrorDetail | None = None,
    ) -> Task | None:
        """Save the new status and its audit events together.

        Returns None when someone else changed the status first.
        """
        now = max(
            utc_now(),
            task.updated_at + timedelta(microseconds=1),
        )
        changed = task.model_copy(
            update={
                "status": status,
                "result": result,
                "error": error,
                "updated_at": now,
                "completed_at": None if status == TaskStatus.RUNNING else now,
            }
        )
        names = {TaskStatus.RUNNING: "task.started", TaskStatus.SUCCEEDED: "task.succeeded"}
        details = {"status": status.value} | ({"code": error.code} if error else {})
        event = self._event(task, names.get(status, "task.failed"), details)
        saved = self._repos.tasks.update(changed, only_if=task.status, events=[*events, event])
        return changed if saved else None

    def _event(self, task: Task, event_type: str, details: dict[str, Any]) -> AuditEvent:
        return new_audit_event(
            event_type,
            actor_id=None,
            trace_id=task.trace_id,
            task_id=task.id,
            document_id=task.document_id,
            details=details,
        )

    def _fail_abandoned_tasks(self) -> None:
        try:
            for task in self._repos.tasks.list_unfinished(utc_now() - ABANDONED_AFTER):
                self._fail(task, interrupted())
        except Exception:
            logger.exception("Cleaning up old tasks failed")


def _written_by_the_ai(result: dict[str, Any]) -> dict[str, Any]:
    """The part of a result that needs the safety check.

    Our own server adds the sources: ids, scores and the person's own file names. The check
    would take a score like 0.8234567891234567 for a credit card. Any other shape is checked
    completely.
    """
    try:
        TaskAnswer.model_validate(result)
    except ValidationError:
        return result
    return {key: value for key, value in result.items() if key != "sources"}
