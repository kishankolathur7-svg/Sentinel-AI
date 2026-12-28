from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import AfterValidator, StringConstraints

from app.schemas.common import Contract, UtcDatetime
from app.schemas.error import ErrorDetail


class TaskStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


def _no_null_character(text: str) -> str:
    # PostgreSQL cannot store it, and nobody types it on purpose.
    if "\0" in text:
        raise ValueError("Remove the null character")
    return text


RequestText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=4000),
    AfterValidator(_no_null_character),
]


class TaskCreate(Contract):
    """What the user sends. There is no user id here: it comes from the token."""

    request: RequestText
    document_id: UUID | None = None


class Task(Contract):
    id: UUID
    owner_id: UUID
    document_id: UUID | None
    request: RequestText
    status: TaskStatus
    intent: str | None
    # The exact shape of a result is not agreed yet (P5 and P4 to confirm).
    result: dict[str, Any] | None
    error: ErrorDetail | None
    # True when no real AI has worked on, or will work on, this task.
    is_mock: bool
    trace_id: str
    created_at: UtcDatetime
    updated_at: UtcDatetime
    completed_at: UtcDatetime | None


class TaskPage(Contract):
    items: list[Task]
    # Send this back as `cursor` to get the next page. Null means there are no more.
    next_cursor: str | None
