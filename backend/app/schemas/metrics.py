from pydantic import Field

from app.schemas.common import Contract, UtcDatetime
from app.schemas.task import TaskStatus


class Metrics(Contract):
    total_tasks: int = Field(ge=0)
    tasks_by_status: dict[TaskStatus, int]
    # Null when no task has finished yet.
    average_duration_seconds: float | None = Field(ge=0)
    is_mock: bool
    generated_at: UtcDatetime
