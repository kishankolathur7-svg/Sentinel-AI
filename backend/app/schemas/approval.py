from enum import StrEnum
from typing import Any
from uuid import UUID

from app.schemas.common import Contract, UtcDatetime


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class Approval(Contract):
    id: UUID
    task_id: UUID
    tool_name: str
    tool_arguments: dict[str, Any]
    reason: str
    status: ApprovalStatus
    requested_at: UtcDatetime
    expires_at: UtcDatetime | None
    decided_at: UtcDatetime | None
    decided_by: UUID | None
