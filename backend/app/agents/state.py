
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from enum import Enum


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class AgentState:
    task_id: str
    task_description: str

    status: TaskStatus = TaskStatus.PENDING
    current_step: Optional[str] = None
    completed_steps: list[str] = field(default_factory=list)

    result: Optional[Any] = None
    error: Optional[str] = None

    retry_count: int = 0
    max_retries: int = 3

    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    def update_status(self, status: TaskStatus):
        allowed_transitions = {
            TaskStatus.PENDING: [TaskStatus.RUNNING],
            TaskStatus.RUNNING: [
                TaskStatus.COMPLETED,
                TaskStatus.FAILED
            ],
            TaskStatus.FAILED: [TaskStatus.PENDING],
            TaskStatus.COMPLETED: []
        }

        if status not in allowed_transitions[self.status]:
            raise ValueError(
                f"Invalid transition: {self.status.value} "
                f"to {status.value}"
            )

        self.status = status
        self.updated_at = datetime.now(timezone.utc)

    def start_step(self, step: str):
        self.current_step = step
        self.updated_at = datetime.now(timezone.utc)

    def complete_step(self, step: str):
        if step not in self.completed_steps:
            self.completed_steps.append(step)

        self.current_step = None
        self.updated_at = datetime.now(timezone.utc)

    def set_result(self, result: Any):
        self.result = result
        self.updated_at = datetime.now(timezone.utc)

    def set_error(self, error: str):
        self.error = error
        self.update_status(TaskStatus.FAILED)

    def retry(self):
        if self.status != TaskStatus.FAILED:
            raise ValueError("Only failed tasks can be retried")

        if self.retry_count >= self.max_retries:
            raise ValueError("Maximum retry limit reached")

        self.retry_count += 1
        self.error = None
        self.update_status(TaskStatus.PENDING)
