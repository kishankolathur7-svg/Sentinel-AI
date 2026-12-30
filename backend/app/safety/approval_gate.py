"""Fail-closed approval enforcement for trusted execution boundaries."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.safety.approval_security import (
    ApprovalBinding,
    ApprovalConsumer,
)


class ApprovalSecurityError(RuntimeError):
    """Approval verification failed without exposing private arguments."""


def require_execution_approval(
    *,
    consumer: ApprovalConsumer | None,
    approval_id: UUID | None,
    actor_id: UUID,
    task_id: UUID,
    tool_name: str,
    arguments: dict[str, Any],
) -> None:
    if consumer is None or not isinstance(approval_id, UUID):
        raise ApprovalSecurityError("Trusted approval required")

    try:
        binding = ApprovalBinding.create(
            actor_id=actor_id,
            task_id=task_id,
            tool_name=tool_name,
            arguments=arguments,
        )

        consumed = consumer.consume(
            approval_id,
            binding,
            now=datetime.now(UTC),
        )
    except Exception:
        raise ApprovalSecurityError("Approval verification failed") from None

    if consumed is not True:
        raise ApprovalSecurityError("Approval invalid, expired, mismatched or already consumed")
