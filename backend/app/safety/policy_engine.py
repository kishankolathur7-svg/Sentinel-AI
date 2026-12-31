from dataclasses import dataclass
from uuid import UUID

from app.auth.models import Role
from app.core.interfaces import PolicyDecision, PolicyOutcome, ToolCall

from .permission_checker import Permission, check_permission
from .trusted_tool_permissions import resolve_tool_permission


@dataclass(frozen=True)
class ExecutionContext:
    """Trusted context constructed by the backend or worker."""

    actor_id: UUID
    role: Role
    task_id: UUID
    task_owner_id: UUID


# Legacy compatibility registry.
# Authorization uses the immutable trusted permission resolver.
TOOL_PERMISSIONS = {
    "read_data": Permission.READ_DATA,
    "generate_report": Permission.GENERATE_REPORT,
}


class SentinelPolicyEngine:
    """Authorize registered tools using trusted execution context."""

    def __init__(self, context: ExecutionContext):
        self.context = context

    def check(
        self,
        call: ToolCall,
        *,
        workflow: str | None = None,
    ) -> PolicyDecision:
        if call.task_id != self.context.task_id:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                reason="Task context mismatch",
            )

        if self.context.actor_id != self.context.task_owner_id:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                reason="Task ownership verification failed",
            )

        permission = resolve_tool_permission(
            call.tool_name,
            workflow=workflow,
        )

        if permission is None:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                reason="Tool is not registered for execution",
            )

        result = check_permission(self.context.role, permission)

        if not result.allowed:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                reason=result.reason,
            )

        # Tools must independently enforce resource ownership
        # and validate their arguments before accessing data.
        return PolicyDecision(
            outcome=PolicyOutcome.ALLOW,
            reason="Tool permission check passed",
        )
