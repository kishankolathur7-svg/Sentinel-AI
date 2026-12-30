from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.schemas.task import TaskStatus as SharedTaskStatus


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


_AGENT_TO_SHARED_STATUS: dict[TaskStatus, SharedTaskStatus] = {
    TaskStatus.PENDING: SharedTaskStatus.QUEUED,
    TaskStatus.RUNNING: SharedTaskStatus.RUNNING,
    TaskStatus.COMPLETED: SharedTaskStatus.SUCCEEDED,
    TaskStatus.FAILED: SharedTaskStatus.FAILED,
}

_SHARED_TO_AGENT_STATUS: dict[SharedTaskStatus, TaskStatus] = {
    SharedTaskStatus.QUEUED: TaskStatus.PENDING,
    SharedTaskStatus.RUNNING: TaskStatus.RUNNING,
    SharedTaskStatus.WAITING_APPROVAL: TaskStatus.RUNNING,
    SharedTaskStatus.CANCEL_REQUESTED: TaskStatus.RUNNING,
    SharedTaskStatus.SUCCEEDED: TaskStatus.COMPLETED,
    SharedTaskStatus.FAILED: TaskStatus.FAILED,
    SharedTaskStatus.CANCELLED: TaskStatus.FAILED,
}


def to_shared_status(status: TaskStatus) -> SharedTaskStatus:
    """Map the local agent status enum to the shared API TaskStatus enum."""
    return _AGENT_TO_SHARED_STATUS[status]


def from_shared_status(status: SharedTaskStatus) -> TaskStatus:
    """Map the shared API TaskStatus enum to the local agent status enum."""
    return _SHARED_TO_AGENT_STATUS[status]


@dataclass
class AgentState:
    task_id: str
    task_description: str

    status: TaskStatus = TaskStatus.PENDING
    current_step: str | None = None
    completed_steps: list[str] = field(default_factory=list)

    result: Any | None = None
    error: str | None = None

    retry_count: int = 0
    max_retries: int = 3

    trace_id: str | None = None
    document_id: str | None = None
    intent: str | None = None
    workflow: str | None = None
    shared_status: SharedTaskStatus = SharedTaskStatus.QUEUED

    step_count: int = 0
    max_steps: int = 20
    executed_call_hashes: list[str] = field(default_factory=list)
    used_approval_ids: list[str] = field(default_factory=list)
    extracted_text: str | None = None
    pending_approval: dict[str, Any] | None = None
    cancel_requested: bool = False
    checkpoint_version: int = 0
    audit_events: list[dict[str, Any]] = field(default_factory=list)

    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def update_status(self, status: TaskStatus) -> None:
        allowed_transitions = {
            TaskStatus.PENDING: [TaskStatus.RUNNING],
            TaskStatus.RUNNING: [TaskStatus.COMPLETED, TaskStatus.FAILED],
            TaskStatus.FAILED: [TaskStatus.PENDING],
            TaskStatus.COMPLETED: [],
        }

        if status not in allowed_transitions[self.status]:
            raise ValueError(f"Invalid transition: {self.status.value} to {status.value}")

        self.status = status
        self.shared_status = _AGENT_TO_SHARED_STATUS[status]
        self.updated_at = datetime.now(UTC)

    def start_step(self, step: str) -> None:
        self.current_step = step
        self.updated_at = datetime.now(UTC)

    def complete_step(self, step: str) -> None:
        if step not in self.completed_steps:
            self.completed_steps.append(step)

        self.current_step = None
        self.updated_at = datetime.now(UTC)

    def record_step_execution(self, step: str) -> None:
        """Increment step counter, enforcing max_steps to prevent infinite loops."""
        if self.step_count >= self.max_steps:
            raise RuntimeError(f"Maximum execution step limit ({self.max_steps}) reached.")
        self.step_count += 1
        self.start_step(step)

    def has_executed_tool(self, input_hash: str) -> bool:
        return input_hash in self.executed_call_hashes

    def mark_tool_executed(self, input_hash: str) -> None:
        if input_hash not in self.executed_call_hashes:
            self.executed_call_hashes.append(input_hash)
            self.updated_at = datetime.now(UTC)

    def request_approval(self, approval_payload: dict[str, Any]) -> None:
        """Pause execution waiting for human-in-the-loop approval."""
        if self.status != TaskStatus.RUNNING:
            raise ValueError("Approval can only be requested while task is running.")
        self.pending_approval = dict(approval_payload)
        self.shared_status = SharedTaskStatus.WAITING_APPROVAL
        self.updated_at = datetime.now(UTC)

    def resume_from_approval(self) -> None:
        """Resume a paused task after an approval decision allows continuation."""
        if self.shared_status != SharedTaskStatus.WAITING_APPROVAL:
            raise ValueError("Task is not waiting for approval.")
        self.pending_approval = None
        self.shared_status = SharedTaskStatus.RUNNING
        self.updated_at = datetime.now(UTC)

    def request_cancel(self) -> None:
        """Mark cancellation requested; executor stops safely at the next checkpoint."""
        if self.status == TaskStatus.COMPLETED or self.shared_status == SharedTaskStatus.CANCELLED:
            raise ValueError("Cannot cancel a task that has already finished.")
        self.cancel_requested = True
        if self.status == TaskStatus.RUNNING:
            self.shared_status = SharedTaskStatus.CANCEL_REQUESTED
        self.updated_at = datetime.now(UTC)

    def mark_cancelled(self, reason: str = "Task was cancelled.") -> None:
        """Transition the task safely to a cancelled terminal state."""
        if self.status == TaskStatus.COMPLETED:
            raise ValueError("Cannot cancel a completed task.")
        self.cancel_requested = True
        self.pending_approval = None
        self.current_step = None
        self.error = reason
        self.status = TaskStatus.FAILED
        self.shared_status = SharedTaskStatus.CANCELLED
        self.updated_at = datetime.now(UTC)

    def set_result(self, result: Any) -> None:
        self.result = result
        self.updated_at = datetime.now(UTC)

    def set_error(self, error: str) -> None:
        self.error = error
        self.update_status(TaskStatus.FAILED)

    def retry(self) -> None:
        if self.status != TaskStatus.FAILED:
            raise ValueError("Only failed tasks can be retried")
        if self.shared_status == SharedTaskStatus.CANCELLED:
            raise ValueError("Cancelled tasks cannot be retried")

        if self.retry_count >= self.max_retries:
            raise ValueError("Maximum retry limit reached")

        self.retry_count += 1
        self.error = None
        self.update_status(TaskStatus.PENDING)

    def to_shared_status(self) -> SharedTaskStatus:
        """Return the authoritative shared TaskStatus value."""
        return self.shared_status

    def to_checkpoint(self) -> dict[str, Any]:
        """Serialize agent execution state into a JSON-compatible checkpoint dict."""
        self.checkpoint_version += 1
        return {
            "task_id": self.task_id,
            "task_description": self.task_description,
            "status": self.status.value,
            "shared_status": self.shared_status.value,
            "current_step": self.current_step,
            "completed_steps": list(self.completed_steps),
            "result": self.result,
            "error": self.error,
            "retry_count": self.retry_count,
            "max_retries": self.max_retries,
            "trace_id": self.trace_id,
            "document_id": self.document_id,
            "intent": self.intent,
            "workflow": self.workflow,
            "step_count": self.step_count,
            "max_steps": self.max_steps,
            "executed_call_hashes": list(self.executed_call_hashes),
            "used_approval_ids": list(self.used_approval_ids),
            "extracted_text": self.extracted_text,
            "pending_approval": dict(self.pending_approval)
            if self.pending_approval is not None
            else None,
            "cancel_requested": self.cancel_requested,
            "checkpoint_version": self.checkpoint_version,
            "audit_events": list(self.audit_events),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_checkpoint(cls, data: dict[str, Any]) -> "AgentState":
        """Restore AgentState from a checkpoint dictionary produced by to_checkpoint()."""
        created_at = datetime.fromisoformat(data["created_at"])
        updated_at = datetime.fromisoformat(data["updated_at"])
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=UTC)

        return cls(
            task_id=data["task_id"],
            task_description=data["task_description"],
            status=TaskStatus(data["status"]),
            shared_status=SharedTaskStatus(data["shared_status"]),
            current_step=data.get("current_step"),
            completed_steps=list(data.get("completed_steps", [])),
            result=data.get("result"),
            error=data.get("error"),
            retry_count=int(data.get("retry_count", 0)),
            max_retries=int(data.get("max_retries", 3)),
            trace_id=data.get("trace_id"),
            document_id=data.get("document_id"),
            intent=data.get("intent"),
            workflow=data.get("workflow"),
            step_count=int(data.get("step_count", 0)),
            max_steps=int(data.get("max_steps", 20)),
            executed_call_hashes=list(data.get("executed_call_hashes", [])),
            used_approval_ids=list(data.get("used_approval_ids", [])),
            extracted_text=data.get("extracted_text"),
            pending_approval=dict(data["pending_approval"])
            if data.get("pending_approval") is not None
            else None,
            cancel_requested=bool(data.get("cancel_requested", False)),
            checkpoint_version=int(data.get("checkpoint_version", 0)),
            audit_events=list(data.get("audit_events", [])),
            created_at=created_at,
            updated_at=updated_at,
        )
