"""Trusted persistent approval execution boundary."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class ExecutionApproval:
    approval_id: UUID
    actor_id: UUID
    task_id: UUID
    step_id: UUID
    tool_name: str
    argument_hash: str


class ExecutionApprovalRepository(Protocol):
    def consume_authorized(self, approval: ExecutionApproval) -> bool:
        """Atomically verify and consume a persistent approval.

        Implementations must verify:
        - Actor ownership and current task status.
        - Step, tool and argument hash binding.
        - Approved status and expiration.
        - Trusted approver authorization.
        - Non-self-approval.
        - Previously unconsumed approval.

        Return True only after successful committed consumption.
        """
        ...
