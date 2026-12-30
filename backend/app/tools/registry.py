"""Validated, policy-gated tool registry for the Sentinel-AI agent system."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.core.interfaces import PolicyDecision, PolicyEngine, PolicyOutcome, ToolCall
from app.reliability.exceptions import ToolExecutionError
from app.safety.safety_pipeline import SafetyPipeline
from app.schemas.common import Contract
from app.tools.schemas import compute_input_hash


class UnknownToolError(ToolExecutionError):
    error_code = "UNKNOWN_TOOL"
    default_message = "The requested tool is not registered."


class InvalidToolArgumentsError(ToolExecutionError):
    error_code = "INVALID_TOOL_ARGUMENTS"
    default_message = "Tool arguments failed schema validation."


class InvalidToolOutputError(ToolExecutionError):
    error_code = "INVALID_TOOL_OUTPUT"
    default_message = "Tool output failed schema validation."


class ToolPolicyDeniedError(ToolExecutionError):
    error_code = "TOOL_POLICY_DENIED"
    default_message = "Policy engine denied execution of this tool."

    def __init__(self, reason: str, decision: PolicyDecision | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.decision = decision


class ApprovalRequiredError(Exception):
    """Raised when PolicyEngine returns NEEDS_APPROVAL for a tool call."""

    def __init__(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        input_hash: str,
        reason: str,
    ) -> None:
        super().__init__(reason)
        self.tool_name = tool_name
        self.arguments = dict(arguments)
        self.input_hash = input_hash
        self.reason = reason


class DuplicateToolCallError(ToolExecutionError):
    error_code = "DUPLICATE_TOOL_CALL"
    default_message = "Duplicate tool execution prevented."


ToolHandler = Callable[[Contract, dict[str, Any]], dict[str, Any] | Contract]


@dataclass(frozen=True)
class ToolSpec:
    """Declarative specification for a registered agent tool."""

    name: str
    description: str
    input_schema: type[Contract]
    output_schema: type[Contract]
    handler: ToolHandler
    safe_to_retry: bool = False
    requires_approval: bool = False
    required_permission: str | None = None


@dataclass(frozen=True)
class ToolExecutionRecord:
    """JSON-serializable record describing a single tool invocation."""

    tool_name: str
    input_hash: str
    policy_outcome: str
    policy_reason: str
    output: dict[str, Any]
    duration_ms: float
    safe_to_retry: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "input_hash": self.input_hash,
            "policy_outcome": self.policy_outcome,
            "policy_reason": self.policy_reason,
            "output": self.output,
            "duration_ms": round(self.duration_ms, 3),
            "safe_to_retry": self.safe_to_retry,
            "metadata": dict(self.metadata),
        }


class ToolRegistry:
    """Registry that validates arguments, enforces policy, and executes tools safely."""

    def __init__(self, safety_pipeline: SafetyPipeline | None = None) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._safety_pipeline = safety_pipeline

    def register(self, spec: ToolSpec) -> None:
        if not spec.name or not spec.name.strip():
            raise ValueError("Tool name cannot be empty.")
        if spec.name in self._tools:
            raise ValueError(f"Tool '{spec.name}' is already registered.")
        self._tools[spec.name] = spec

    def has(self, name: str) -> bool:
        return name in self._tools

    def get(self, name: str) -> ToolSpec:
        if name not in self._tools:
            raise UnknownToolError(f"Tool '{name}' is not registered.")
        return self._tools[name]

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "safe_to_retry": spec.safe_to_retry,
                "requires_approval": spec.requires_approval,
                "required_permission": spec.required_permission,
                "input_fields": sorted(spec.input_schema.model_fields.keys()),
                "output_fields": sorted(spec.output_schema.model_fields.keys()),
            }
            for spec in self._tools.values()
        ]

    def validate_arguments(self, tool_name: str, arguments: dict[str, Any]) -> Contract:
        spec = self.get(tool_name)
        if not isinstance(arguments, dict):
            raise InvalidToolArgumentsError("Tool arguments must be a dictionary.")
        try:
            return spec.input_schema.model_validate(arguments)
        except ValidationError as exc:
            raise InvalidToolArgumentsError(f"Invalid arguments for tool '{tool_name}'.") from exc

    def _validate_output(self, spec: ToolSpec, raw_output: dict[str, Any] | Contract) -> dict:
        try:
            if isinstance(raw_output, spec.output_schema):
                validated = raw_output
            elif isinstance(raw_output, Contract):
                validated = spec.output_schema.model_validate(raw_output.model_dump())
            else:
                validated = spec.output_schema.model_validate(raw_output)
        except ValidationError as exc:
            raise InvalidToolOutputError(f"Invalid output from tool '{spec.name}'.") from exc
        return validated.model_dump(mode="json")

    def execute(
        self,
        call: ToolCall,
        *,
        policy_engine: PolicyEngine,
        role: str | None = None,
        executed_hashes: set[str] | None = None,
        approved_hashes: set[str] | None = None,
        context: dict[str, Any] | None = None,
        prevent_duplicates: bool = True,
    ) -> ToolExecutionRecord:
        """Validate, policy-check, deduplicate, execute, and output-validate a ToolCall."""
        spec = self.get(call.tool_name)
        validated_input = self.validate_arguments(call.tool_name, call.arguments)
        canonical_args = validated_input.model_dump(mode="json")
        input_hash = compute_input_hash(call.tool_name, canonical_args)

        if prevent_duplicates and executed_hashes is not None and input_hash in executed_hashes:
            raise DuplicateToolCallError(
                f"Tool '{call.tool_name}' with identical arguments was already executed."
            )

        # Optional RBAC check via P4's SafetyPipeline when a role is supplied.
        if role is not None and spec.required_permission is not None:
            if self._safety_pipeline is not None:
                permission_result = self._safety_pipeline.check_action(
                    role, spec.required_permission
                )
                if not permission_result.allowed:
                    raise ToolPolicyDeniedError(permission_result.reason)

        # Mandatory P4 PolicyEngine check before EVERY tool execution.
        decision = policy_engine.check(call)
        if decision.outcome == PolicyOutcome.DENY:
            raise ToolPolicyDeniedError(decision.reason, decision=decision)

        is_pre_approved = approved_hashes is not None and input_hash in approved_hashes
        if (
            decision.outcome == PolicyOutcome.NEEDS_APPROVAL or spec.requires_approval
        ) and not is_pre_approved:
            reason = (
                decision.reason
                if decision.outcome == PolicyOutcome.NEEDS_APPROVAL
                else f"Tool '{spec.name}' requires human approval."
            )
            raise ApprovalRequiredError(
                tool_name=call.tool_name,
                arguments=canonical_args,
                input_hash=input_hash,
                reason=reason,
            )

        start = time.perf_counter()
        raw_output = spec.handler(validated_input, context or {})
        duration_ms = (time.perf_counter() - start) * 1000.0
        validated_output = self._validate_output(spec, raw_output)

        if executed_hashes is not None:
            executed_hashes.add(input_hash)

        return ToolExecutionRecord(
            tool_name=call.tool_name,
            input_hash=input_hash,
            policy_outcome=decision.outcome.value,
            policy_reason=decision.reason,
            output=validated_output,
            duration_ms=duration_ms,
            safe_to_retry=spec.safe_to_retry,
        )
