"""Trusted runtime safety integration for Sentinel AI."""

import json
from collections.abc import Callable
from copy import deepcopy
from typing import Any
from uuid import UUID

from app.auth.models import CurrentUser
from app.core.interfaces import PolicyDecision, PolicyOutcome, ToolCall
from app.core.repositories import AuditRepository
from app.evaluation.output_evaluator import SentinelOutputEvaluator
from app.rag.safe_workflow import RAGSafetyError
from app.safety.approval_security import canonical_argument_hash
from app.safety.execution_approval import (
    ExecutionApproval,
    ExecutionApprovalRepository,
)
from app.safety.policy_engine import ExecutionContext, SentinelPolicyEngine
from app.safety.safety_pipeline import safety_pipeline
from app.safety.structured_output import validate_structured_output
from app.schemas.audit import new_audit_event
from app.schemas.task import Task, TaskStatus


class RuntimeSafetyError(RuntimeError):
    """Safe error exposed when runtime execution is rejected."""


class ApprovalRequiredError(RuntimeSafetyError):
    """Signal that execution must pause for trusted approval."""

    error_code = "APPROVAL_REQUIRED"
    retryable = False

    def __init__(self) -> None:
        super().__init__("Tool execution requires approval")


class RuntimeGuard:
    """Enforce safety at trusted worker execution boundaries."""

    def __init__(
        self,
        *,
        user: CurrentUser,
        task: Task,
        audit_repository: AuditRepository,
        approval_repository: ExecutionApprovalRepository | None = None,
    ) -> None:
        if user.id != task.owner_id:
            raise RuntimeSafetyError("Task ownership mismatch")

        self.user = user
        self.task = task
        self.audit_repository = audit_repository
        self.approval_repository = approval_repository

        self.policy = SentinelPolicyEngine(
            ExecutionContext(
                actor_id=user.id,
                role=user.role,
                task_id=task.id,
                task_owner_id=task.owner_id,
            )
        )

        self.evaluator = SentinelOutputEvaluator()

    def _audit(
        self,
        event_type: str,
        details: dict[str, Any],
    ) -> None:
        self.audit_repository.add(
            new_audit_event(
                event_type,
                actor_id=self.user.id,
                task_id=self.task.id,
                document_id=self.task.document_id,
                trace_id=self.task.trace_id,
                details=details,
            )
        )

    def _block_tool(self, stage: str, message: str) -> None:
        self._audit(
            "safety.tool_blocked",
            {"stage": stage},
        )
        raise RuntimeSafetyError(message)

    def _check_policy(
        self,
        call: ToolCall,
        *,
        workflow: str | None = None,
    ) -> PolicyDecision:
        try:
            if call.tool_name == "task_processor":
                decision = self.policy.check(
                    call.model_copy(deep=True),
                    workflow=workflow,
                )
            else:
                decision = self.policy.check(call.model_copy(deep=True))
        except Exception:
            self._audit(
                "safety.tool_blocked",
                {"stage": "policy_failure"},
            )
            raise RuntimeSafetyError("Tool policy verification failed") from None

        if (
            not isinstance(decision, PolicyDecision)
            or not isinstance(decision.outcome, PolicyOutcome)
            or not isinstance(decision.reason, str)
            or not decision.reason.strip()
        ):
            self._block_tool(
                "invalid_policy_decision",
                "Invalid tool policy decision",
            )

        if decision.outcome is PolicyOutcome.DENY:
            self._block_tool(
                "policy",
                "Tool execution denied",
            )

        if decision.outcome not in (
            PolicyOutcome.ALLOW,
            PolicyOutcome.NEEDS_APPROVAL,
        ):
            self._block_tool(
                "invalid_policy_decision",
                "Invalid tool policy decision",
            )

        return decision

    def check_input(self) -> None:
        context = self.policy.context

        if (
            self.user.id != self.task.owner_id
            or context.actor_id != self.user.id
            or context.task_id != self.task.id
            or context.task_owner_id != self.task.owner_id
            or context.role != self.user.role
        ):
            self._audit(
                "safety.runtime_blocked",
                {"stage": "execution_context"},
            )
            raise RuntimeSafetyError("Execution context mismatch")

        if self.task.status != TaskStatus.RUNNING:
            self._audit(
                "safety.runtime_blocked",
                {"stage": "task_status"},
            )
            raise RuntimeSafetyError("Task is not running")

        result = safety_pipeline.check_input(self.task.request)

        if not result.allowed:
            self._audit(
                "safety.runtime_blocked",
                {"stage": "input"},
            )
            raise RuntimeSafetyError("Unsafe task request")

        self._audit(
            "safety.runtime_input_passed",
            {"passed": True},
        )

    def execute_tool(
        self,
        call: ToolCall,
        *,
        executor: Callable[[dict[str, Any]], dict[str, Any]],
        authorize_resources: Callable[[ToolCall], bool],
        approval_id: UUID | None = None,
        step_id: UUID | None = None,
        workflow: str | None = None,
        requires_approval: bool = False,
    ) -> dict[str, Any]:
        self.check_input()

        if not isinstance(call, ToolCall):
            self._block_tool(
                "invalid_call",
                "Invalid tool call",
            )

        try:
            call = call.model_copy(deep=True)
            call = ToolCall.model_validate(call.model_dump(mode="python"))
        except Exception:
            self._audit(
                "safety.tool_blocked",
                {"stage": "invalid_call"},
            )
            raise RuntimeSafetyError("Invalid tool call") from None

        if call.task_id != self.task.id:
            self._block_tool(
                "task_context",
                "Tool task context mismatch",
            )

        if not call.tool_name.strip():
            self._block_tool(
                "invalid_call",
                "Invalid tool name",
            )

        arguments = validate_structured_output(call.arguments)

        if not arguments.passed:
            self._block_tool(
                "arguments",
                "Unsafe tool arguments",
            )

        if type(requires_approval) is not bool:
            self._block_tool(
                "invalid_approval_requirement",
                "Invalid tool approval requirement",
            )

        decision = self._check_policy(
            call,
            workflow=workflow,
        )

        try:
            approved_arguments = deepcopy(call.arguments)
            authorization_call = call.model_copy(deep=True)

            before = json.dumps(
                authorization_call.model_dump(mode="json"),
                sort_keys=True,
                allow_nan=False,
            )

            authorized = authorize_resources(authorization_call)

            after = json.dumps(
                authorization_call.model_dump(mode="json"),
                sort_keys=True,
                allow_nan=False,
            )
        except Exception:
            self._audit(
                "safety.tool_blocked",
                {"stage": "resource_check"},
            )
            raise RuntimeSafetyError("Resource authorization failed") from None

        if before != after:
            self._block_tool(
                "argument_mutation",
                "Tool authorization modified the call",
            )

        if authorized is not True:
            self._block_tool(
                "resource_authorization",
                "Resource access denied",
            )

        self.check_input()

        if (
            requires_approval
            or decision.outcome is PolicyOutcome.NEEDS_APPROVAL
            or approval_id is not None
        ):
            if (
                self.approval_repository is None
                or not isinstance(approval_id, UUID)
                or not isinstance(step_id, UUID)
            ):
                self._audit(
                    "safety.tool_approval_required",
                    {"stage": "policy"},
                )
                raise ApprovalRequiredError()

            try:
                binding = ExecutionApproval(
                    approval_id=approval_id,
                    actor_id=self.user.id,
                    task_id=self.task.id,
                    step_id=step_id,
                    tool_name=call.tool_name,
                    argument_hash=canonical_argument_hash(approved_arguments),
                )
                consumed = self.approval_repository.consume_authorized(binding)
            except Exception:
                self._block_tool(
                    "approval_verification",
                    "Approval verification failed",
                )

            if consumed is not True:
                self._block_tool(
                    "approval_rejected",
                    "Approval is invalid or already consumed",
                )

            self.check_input()
            self._audit(
                "safety.tool_approval_consumed",
                {"passed": True},
            )

        self._audit(
            "safety.tool_authorized",
            {"passed": True},
        )

        try:
            output = executor(approved_arguments)
        except RAGSafetyError:
            self._audit(
                "reliability.tool_failed",
                {
                    "stage": "execution",
                    "error_code": "RAG_SAFETY_BLOCKED",
                    "retryable": False,
                },
            )
            raise RAGSafetyError() from None
        except Exception:
            self._audit(
                "reliability.tool_failed",
                {"stage": "execution"},
            )
            raise RuntimeSafetyError("Tool execution failed") from None

        if not isinstance(output, dict):
            self._audit(
                "safety.tool_output_blocked",
                {"stage": "output_type"},
            )
            raise RuntimeSafetyError("Invalid tool output")

        if not validate_structured_output(output).passed:
            self._audit(
                "safety.tool_output_blocked",
                {"stage": "output"},
            )
            raise RuntimeSafetyError("Unsafe tool output")

        self._audit(
            "safety.tool_output_passed",
            {"passed": True},
        )

        return output

    def validate_final_output(
        self,
        output: dict[str, Any],
    ) -> dict[str, Any]:
        self.check_input()

        result = self.evaluator.evaluate(self.task, output)

        if not result.passed:
            self._audit(
                "evaluation.runtime_failed",
                {"passed": False},
            )
            raise RuntimeSafetyError("Task output rejected")

        self._audit(
            "evaluation.runtime_passed",
            {"passed": True},
        )

        return output
