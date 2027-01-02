"""Sentinel-AI agent runner and execution lifecycle orchestrator.

Implements ``app.core.interfaces.AgentRunner`` by coordinating:
- P4 input/output safety checks (``SafetyPipeline``)
- P3 intent classification (``IntentClassifier``) + workflow selection
- P5 task planning (``TaskPlanner``) and checkpointable ``AgentState``
- P5 validated, policy-gated tool execution (``ToolRegistry`` + ``PolicyEngine``)
- P4 reliability controls (``RetryConfig``, deadlines, fallback)
- P4 evaluation gating (``OutputEvaluator``)
- Structured redacted audit events (``AgentAuditLogger``)
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4, uuid5

from app.agents.audit import AgentAuditLogger
from app.agents.planner import TaskPlanner
from app.agents.protocols import CancelChecker, CheckpointStore
from app.agents.runtime_integration import build_resource_authorizer
from app.agents.state import AgentState, TaskStatus
from app.core.interfaces import (
    Embedder,
    IntentClassifier,
    LLMGateway,
    OutputEvaluator,
    PolicyEngine,
    PolicyOutcome,
    RetrievedChunk,
    Retriever,
    ToolCall,
)
from app.core.mocks import MockPolicyEngine
from app.core.repositories import AuditRepository, ChunkRepository, DocumentRepository, FileStorage
from app.rag.safe_workflow import RAGSafetyError
from app.reliability.exceptions import (
    OperationTimeoutError,
    RetryExhaustedError,
    SentinelError,
    ServiceUnavailableError,
)
from app.reliability.retry import RetryConfig, retry
from app.safety.approval_security import canonical_argument_hash
from app.safety.runtime_guard import (
    ApprovalRequiredError as GuardApprovalRequiredError,
)
from app.safety.runtime_guard import (
    RuntimeGuard,
    RuntimeSafetyError,
)
from app.safety.safety_pipeline import SafetyPipeline
from app.schemas.approval import Approval, ApprovalStatus
from app.schemas.common import utc_now
from app.schemas.document import Document
from app.schemas.error import ErrorDetail
from app.schemas.task import Task
from app.schemas.task import TaskStatus as SharedTaskStatus
from app.services.errors import WorkError
from app.tools.builtins import build_default_registry
from app.tools.registry import (
    ApprovalRequiredError,
    DuplicateToolCallError,
    ToolExecutionRecord,
    ToolPolicyDeniedError,
    ToolRegistry,
)
from app.tools.schemas import compute_argument_hash, compute_input_hash
from app.workflows.common import WorkflowContext, WorkflowResult
from app.workflows.csv_analysis import run_csv_analysis
from app.workflows.document_qa import run_document_qa
from app.workflows.report_generation import run_report_generation
from app.workflows.selector import WorkflowSelector
from app.workflows.summarization import run_document_summarization
from app.workflows.unsupported import run_general_task, run_unsupported_intent

_WORKFLOW_HANDLERS: dict[str, Callable[[WorkflowContext], WorkflowResult]] = {
    "document_qa": run_document_qa,
    "document_summarization": run_document_summarization,
    "csv_analysis": run_csv_analysis,
    "report_generation": run_report_generation,
    "general_task": run_general_task,
    "unsupported": run_unsupported_intent,
}

# Workflow-dependent permissions enforced when task_processor dispatches internal workflows.
# general_task is intentionally omitted so guarded/production runs deny it by default.
_WORKFLOW_PERMISSIONS: dict[str, str] = {
    "document_qa": "read_data",
    "document_summarization": "read_data",
    "csv_analysis": "read_data",
    "report_generation": "generate_report",
}


@dataclass(frozen=True)
class AgentRunnerConfig:
    """Operational safety limits for SentinelAgentRunner."""

    max_steps: int = 20
    max_retries: int = 2
    deadline_seconds: float = 60.0
    retry_config: RetryConfig = field(
        default_factory=lambda: RetryConfig(
            max_attempts=2,
            initial_delay=0.0,
            backoff_multiplier=1.0,
            max_delay=0.0,
        )
    )
    prevent_duplicate_tools: bool = True
    require_runtime_guard: bool = False

    def __post_init__(self) -> None:
        if type(self.max_steps) is not int or self.max_steps < 1:
            raise ValueError("max_steps must be a positive integer.")
        if type(self.max_retries) is not int or self.max_retries < 0:
            raise ValueError("max_retries cannot be negative.")
        if self.deadline_seconds <= 0:
            raise ValueError("deadline_seconds must be positive.")


def _safe_error(code: str, message: str, trace_id: str, *, retryable: bool = False) -> dict:
    return ErrorDetail(
        code=code,
        message=message,
        trace_id=trace_id,
        retryable=retryable,
    ).model_dump(mode="json")


def _approval_step_id(
    task_id: UUID,
    workflow: str,
    step: dict[str, Any],
    arguments: dict[str, Any],
) -> UUID:
    """Derive a stable identity for one exact planned tool execution."""
    identity = canonical_argument_hash(
        {
            "version": 1,
            "workflow": workflow,
            "step_id": step["step_id"],
            "action": step["action"],
            "tool_name": step["tool_name"],
            "argument_hash": canonical_argument_hash(arguments),
        }
    )
    return uuid5(task_id, identity)


@dataclass(frozen=True)
class _GuardedResumeApproval:
    approval_id: UUID
    step_id: UUID
    step_key: str
    workflow: str
    tool_name: str
    argument_hash: str


class SentinelAgentRunner:
    """Production-ready AgentRunner enforcing safety, policy, reliability, and auditability."""

    def __init__(
        self,
        *,
        policy_engine: PolicyEngine | None = None,
        safety_pipeline: SafetyPipeline | None = None,
        output_evaluator: OutputEvaluator | None = None,
        intent_classifier: IntentClassifier | None = None,
        llm: LLMGateway | None = None,
        embedder: Embedder | None = None,
        retriever: Retriever | None = None,
        chunk_repository: ChunkRepository | None = None,
        file_storage: FileStorage | None = None,
        audit_repository: AuditRepository | None = None,
        checkpoint_store: CheckpointStore | None = None,
        tool_registry: ToolRegistry | None = None,
        planner: TaskPlanner | None = None,
        workflow_selector: WorkflowSelector | None = None,
        config: AgentRunnerConfig | None = None,
        fallback_handler: Callable[[WorkflowContext], WorkflowResult] | None = None,
    ) -> None:
        # Fail-safe default: deny every tool call if no real PolicyEngine is provided.
        self._policy_engine: PolicyEngine = (
            policy_engine if policy_engine is not None else MockPolicyEngine()
        )
        self._safety = safety_pipeline or SafetyPipeline()
        self._evaluator = output_evaluator
        self._intent_classifier = intent_classifier
        self._llm = llm
        self._embedder = embedder
        self._retriever = retriever
        self._chunk_repository = chunk_repository
        self._file_storage = file_storage
        self._audit_repository = audit_repository
        self._checkpoints = checkpoint_store
        self._registry = tool_registry or build_default_registry(safety_pipeline=self._safety)
        self._planner = planner or TaskPlanner()
        self._selector = workflow_selector or WorkflowSelector(intent_classifier=intent_classifier)
        self._config = config or AgentRunnerConfig()
        self._fallback_handler = fallback_handler

    def run(self, task: Task, document: Document | None) -> dict[str, Any]:
        """Execute a task matching the shared ``AgentRunner`` protocol."""
        return self.execute(task, document)

    def execute(
        self,
        task: Task,
        document: Document | None = None,
        *,
        document_bytes: bytes | None = None,
        role: str | None = None,
        state: AgentState | None = None,
        approved_hashes: set[str] | None = None,
        _resume_approval: _GuardedResumeApproval | None = None,
        cancel_check: CancelChecker | None = None,
        rag_candidates: list[tuple[RetrievedChunk, list[float]]] | None = None,
        runtime_guard: RuntimeGuard | None = None,
        document_repository: DocumentRepository | None = None,
    ) -> dict[str, Any]:
        """Run the full guarded agent lifecycle and return a JSON-serializable result."""
        audit = AgentAuditLogger(
            repository=runtime_guard.audit_repository
            if runtime_guard is not None and self._audit_repository is None
            else self._audit_repository
        )
        effective_role = runtime_guard.user.role.value if runtime_guard is not None else role
        start_time = time.monotonic()
        deadline = start_time + self._config.deadline_seconds

        agent_state = state or AgentState(
            task_id=str(task.id),
            task_description=task.request,
            trace_id=task.trace_id,
            document_id=str(document.id) if document is not None else None,
            max_retries=self._config.max_retries,
            max_steps=self._config.max_steps,
        )

        if agent_state.status == TaskStatus.PENDING:
            agent_state.update_status(TaskStatus.RUNNING)
            self._save_checkpoint(task.id, agent_state)

        # Fail closed when production/strict mode requires RuntimeGuard.
        if self._config.require_runtime_guard and runtime_guard is None:
            return self._fail(
                task,
                agent_state,
                audit,
                code="RUNTIME_GUARD_REQUIRED",
                message="RuntimeGuard is required for tool execution.",
                retryable=False,
            )

        # 1. Input safety validation (P4 SafetyPipeline).
        input_safety = self._safety.check_input(task.request)
        if not input_safety.allowed:
            audit.record(
                "agent.input_blocked",
                task_id=task.id,
                trace_id=task.trace_id,
                document_id=document.id if document is not None else None,
                details={
                    "reason": input_safety.reason,
                    "risk_level": input_safety.risk_level.value,
                    "violations": list(input_safety.violations),
                },
            )
            return self._fail(
                task,
                agent_state,
                audit,
                code="INPUT_SAFETY_BLOCKED",
                message=input_safety.reason,
                retryable=False,
            )

        # 2. Intent classification & workflow selection (P3 + P5).
        workflow_name, prediction = self._selector.select(task.request, document)
        if _resume_approval is not None and (
            runtime_guard is None or workflow_name != _resume_approval.workflow
        ):
            return self._fail(
                task,
                agent_state,
                audit,
                code="APPROVAL_MISMATCH",
                message="Approved workflow no longer matches.",
                retryable=False,
                workflow=workflow_name,
            )

        agent_state.intent = prediction.intent if prediction is not None else workflow_name
        agent_state.workflow = workflow_name
        audit.record(
            "agent.workflow_selected",
            task_id=task.id,
            trace_id=task.trace_id,
            document_id=document.id if document is not None else None,
            details={
                "workflow": workflow_name,
                "intent": agent_state.intent,
                "confidence": prediction.confidence if prediction is not None else None,
                "is_mock_intent": prediction.is_mock if prediction is not None else True,
            },
        )

        # Handle unsupported intents explicitly without executing tools.
        if workflow_name == "unsupported":
            unsupported = run_unsupported_intent(WorkflowContext(task=task, document=document))
            audit.record(
                "agent.unsupported_intent",
                task_id=task.id,
                trace_id=task.trace_id,
                document_id=document.id if document is not None else None,
                details={"intent": agent_state.intent},
            )
            return self._fail(
                task,
                agent_state,
                audit,
                code="UNSUPPORTED_INTENT",
                message=unsupported.summary,
                retryable=False,
                workflow="unsupported",
                extra_data=unsupported.data,
            )

        # 3. Task planning (P5 TaskPlanner).
        try:
            plan = self._planner.plan(task, document)
        except (TypeError, ValueError) as exc:
            return self._fail(
                task,
                agent_state,
                audit,
                code="PLANNING_ERROR",
                message=str(exc),
                retryable=False,
                workflow=workflow_name,
            )

        audit.record(
            "agent.plan_created",
            task_id=task.id,
            trace_id=task.trace_id,
            document_id=document.id if document is not None else None,
            details={
                "total_steps": plan["total_steps"],
                "requires_document": plan["requires_document"],
                "actions": [step["action"] for step in plan["steps"]],
            },
        )
        self._save_checkpoint(task.id, agent_state)

        if _resume_approval is not None:
            remaining = [
                step
                for step in plan["steps"]
                if f"{step['step_id']}:{step['action']}" not in agent_state.completed_steps
            ]

            try:
                if not remaining:
                    raise ValueError("No pending step")

                first = remaining[0]
                first_key = f"{first['step_id']}:{first['action']}"
                first_args = self._registry.validate_arguments(
                    first["tool_name"], first["arguments"]
                ).model_dump(mode="json")

                matches = (
                    first_key == _resume_approval.step_key
                    and first["tool_name"] == _resume_approval.tool_name
                    and canonical_argument_hash(first_args) == _resume_approval.argument_hash
                    and _approval_step_id(task.id, workflow_name, first, first_args)
                    == _resume_approval.step_id
                )
            except Exception:
                matches = False

            if not matches:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="APPROVAL_MISMATCH",
                    message="Approved step no longer matches the execution plan.",
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                )

        # Load document bytes lazily from FileStorage if not passed in memory.
        loaded_bytes = document_bytes
        if loaded_bytes is None and document is not None and self._file_storage is not None:
            loaded_bytes = self._file_storage.read(document.id)

        # Mutable execution context shared across planned steps.
        extracted_text: str | None = agent_state.extracted_text
        workflow_result: WorkflowResult | None = None
        executed_hashes: set[str] = set(agent_state.executed_call_hashes)
        effective_approved = set(approved_hashes or ())
        tool_records: list[dict[str, Any]] = []

        def run_selected_workflow(request_text: str, doc_id: UUID | None) -> dict[str, Any]:
            nonlocal workflow_result
            # Enforce workflow-dependent permissions; unknown/general workflows are denied in
            # guarded runs (and whenever a role is active).
            required_perm = _WORKFLOW_PERMISSIONS.get(workflow_name)
            if required_perm is None:
                if runtime_guard is not None or effective_role is not None:
                    raise ToolPolicyDeniedError(f"Workflow '{workflow_name}' is denied by default.")
            elif effective_role is not None:
                perm = self._safety.check_action(effective_role, required_perm)
                if not perm.allowed:
                    raise ToolPolicyDeniedError(perm.reason)
            authorized_ids = {document.id} if document is not None else None
            wf_context = WorkflowContext(
                task=task,
                document=document,
                document_bytes=loaded_bytes,
                extracted_text=extracted_text,
                llm=self._llm,
                embedder=self._embedder,
                retriever=self._retriever,
                chunk_repository=self._chunk_repository,
                rag_candidates=list(rag_candidates or ()),
                authorized_document_ids=authorized_ids,
                audit_callback=lambda event_type, details: audit.record(
                    event_type,
                    task_id=task.id,
                    trace_id=task.trace_id,
                    document_id=document.id if document is not None else None,
                    details=details,
                ),
                safety_pipeline=self._safety,
                extra={
                    "require_safe_rag": (
                        runtime_guard is not None or self._config.require_runtime_guard
                    ),
                    "require_semantic_grounding": (
                        runtime_guard is not None or self._config.require_runtime_guard
                    ),
                },
            )
            handler = _WORKFLOW_HANDLERS.get(workflow_name, run_general_task)
            try:
                result = handler(wf_context)
            except (ServiceUnavailableError, OperationTimeoutError, RetryExhaustedError) as err:
                if self._fallback_handler is None:
                    raise
                audit.record(
                    "agent.reliability_fallback",
                    task_id=task.id,
                    trace_id=task.trace_id,
                    document_id=document.id if document is not None else None,
                    details={"error_code": err.error_code, "workflow": workflow_name},
                )
                result = self._fallback_handler(wf_context)
            workflow_result = result
            return result.to_dict()

        # 4. Execute planned steps in dependency order.
        for step in plan["steps"]:
            step_key = f"{step['step_id']}:{step['action']}"

            if step_key in agent_state.completed_steps:
                continue

            if agent_state.cancel_requested or (cancel_check is not None and cancel_check(task.id)):
                return self._cancel(task, agent_state, audit, plan, workflow_name)

            if time.monotonic() >= deadline:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="OPERATION_TIMEOUT",
                    message="Agent execution exceeded its deadline.",
                    retryable=True,
                    workflow=workflow_name,
                    plan=plan,
                )

            try:
                agent_state.record_step_execution(step_key)
            except RuntimeError as exc:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="MAX_STEPS_EXCEEDED",
                    message=str(exc),
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                )

            audit.record(
                "agent.step_started",
                task_id=task.id,
                trace_id=task.trace_id,
                document_id=document.id if document is not None else None,
                details={
                    "step_id": step["step_id"],
                    "action": step["action"],
                    "tool_name": step["tool_name"],
                },
            )

            call = ToolCall(
                task_id=task.id,
                tool_name=step["tool_name"],
                arguments=step["arguments"],
            )
            step_context: dict[str, Any] = {
                "task": task,
                "document": document,
                "document_bytes": loaded_bytes,
                "safety_pipeline": self._safety,
                "workflow_processor": run_selected_workflow,
                "workflow_name": workflow_name,
                "resume_approval": (
                    _resume_approval
                    if _resume_approval is not None and step_key == _resume_approval.step_key
                    else None
                ),
                "result_text": workflow_result.summary if workflow_result is not None else "",
            }

            try:
                record = self._execute_step_with_retry(
                    call=call,
                    role=effective_role,
                    executed_hashes=executed_hashes,
                    approved_hashes=effective_approved,
                    context=step_context,
                    audit=audit,
                    task=task,
                    document=document,
                    runtime_guard=runtime_guard,
                    document_repository=document_repository,
                )
            except GuardApprovalRequiredError:
                validated_args = self._registry.validate_arguments(
                    call.tool_name, call.arguments
                ).model_dump(mode="json")
                guard_input_hash = compute_input_hash(call.tool_name, validated_args)
                approval_payload = {
                    "id": str(uuid4()),
                    "task_id": str(task.id),
                    "tool_name": call.tool_name,
                    "tool_arguments": validated_args,
                    "argument_hash": compute_argument_hash(validated_args),
                    "input_hash": guard_input_hash,
                    "execution_step_id": str(
                        _approval_step_id(task.id, workflow_name, step, validated_args)
                    ),
                    "workflow": workflow_name,
                    "reason": "Tool execution requires approval",
                    "status": ApprovalStatus.PENDING.value,
                    "requested_at": utc_now().isoformat(),
                    "step_id": step["step_id"],
                    "action": step["action"],
                }
                agent_state.request_approval(approval_payload)
                audit.record(
                    "agent.approval_requested",
                    task_id=task.id,
                    trace_id=task.trace_id,
                    document_id=document.id if document is not None else None,
                    details={
                        "tool_name": call.tool_name,
                        "input_hash": guard_input_hash,
                        "reason": "Tool execution requires approval",
                    },
                )
                self._save_checkpoint(task.id, agent_state)
                return self._build_response(
                    task=task,
                    state=agent_state,
                    audit=audit,
                    summary=f"Waiting for approval to run '{call.tool_name}'.",
                    workflow=workflow_name,
                    plan=plan,
                    pending_approval=approval_payload,
                    tool_records=tool_records,
                )
            except ApprovalRequiredError as exc:
                approval_payload = {
                    "id": str(uuid4()),
                    "task_id": str(task.id),
                    "tool_name": exc.tool_name,
                    "tool_arguments": exc.arguments,
                    "argument_hash": compute_argument_hash(exc.arguments),
                    "input_hash": exc.input_hash,
                    "reason": exc.reason,
                    "status": ApprovalStatus.PENDING.value,
                    "requested_at": utc_now().isoformat(),
                    "step_id": step["step_id"],
                    "action": step["action"],
                }
                agent_state.request_approval(approval_payload)
                audit.record(
                    "agent.approval_requested",
                    task_id=task.id,
                    trace_id=task.trace_id,
                    document_id=document.id if document is not None else None,
                    details={
                        "tool_name": exc.tool_name,
                        "input_hash": exc.input_hash,
                        "reason": exc.reason,
                    },
                )
                self._save_checkpoint(task.id, agent_state)
                return self._build_response(
                    task=task,
                    state=agent_state,
                    audit=audit,
                    summary=f"Waiting for approval to run '{exc.tool_name}'.",
                    workflow=workflow_name,
                    plan=plan,
                    pending_approval=approval_payload,
                    tool_records=tool_records,
                )
            except ToolPolicyDeniedError as exc:
                audit.record(
                    "agent.policy_denied",
                    task_id=task.id,
                    trace_id=task.trace_id,
                    document_id=document.id if document is not None else None,
                    details={"tool_name": call.tool_name, "reason": exc.reason},
                )
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="POLICY_DENIED",
                    message=exc.reason,
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )
            except RuntimeSafetyError as exc:
                audit.record(
                    "agent.runtime_blocked",
                    task_id=task.id,
                    trace_id=task.trace_id,
                    document_id=document.id if document is not None else None,
                    details={"tool_name": call.tool_name, "reason": str(exc)},
                )
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="RUNTIME_SAFETY_BLOCKED",
                    message=str(exc),
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )
            except DuplicateToolCallError as exc:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code=exc.error_code,
                    message=exc.message,
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )
            except WorkError as exc:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code=exc.code,
                    message=exc.message,
                    retryable=exc.retryable,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )
            except RAGSafetyError:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code=RAGSafetyError.error_code,
                    message=RAGSafetyError.default_message,
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )
            except SentinelError as exc:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code=exc.error_code,
                    message=exc.message,
                    retryable=exc.retryable,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )
            except ValueError as exc:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="STEP_FAILED",
                    message=str(exc),
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )

            agent_state.mark_tool_executed(record.input_hash)
            agent_state.complete_step(step_key)
            tool_records.append(record.to_dict())

            # Avoid duplicate audit events when RuntimeGuard already writes to the same repository.
            if runtime_guard is None or audit._repository is not runtime_guard.audit_repository:
                audit.record(
                    "agent.tool_executed",
                    task_id=task.id,
                    trace_id=task.trace_id,
                    document_id=document.id if document is not None else None,
                    details={
                        "tool_name": record.tool_name,
                        "input_hash": record.input_hash,
                        "policy_outcome": record.policy_outcome,
                        "duration_ms": round(record.duration_ms, 3),
                    },
                )

            # Capture outputs needed by downstream steps.
            if step["action"] == "extract_content":
                extracted_text = record.output.get("text")
                agent_state.extracted_text = extracted_text
            elif step["action"] == "validate_document" and not record.output.get("valid", False):
                issues = "; ".join(record.output.get("issues", ["Document validation failed."]))
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="DOCUMENT_INVALID",
                    message=issues,
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )
            elif step["action"] == "validate_result" and not record.output.get("allowed", False):
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="OUTPUT_SAFETY_BLOCKED",
                    message=record.output.get("reason", "Output failed safety validation."),
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    tool_records=tool_records,
                )

            self._save_checkpoint(task.id, agent_state)

        final_summary = workflow_result.summary if workflow_result is not None else ""
        final_data = workflow_result.data if workflow_result is not None else {}
        final_sources = workflow_result.sources if workflow_result is not None else []
        is_mock = workflow_result.is_mock if workflow_result is not None else True

        candidate_output: dict[str, Any] = {
            "answer": final_summary,
            "summary": final_summary,
            "data": final_data,
            "sources": final_sources,
            "workflow": workflow_name,
            "is_mock": is_mock,
        }

        # 5. Output evaluation gating (P4 RuntimeGuard or OutputEvaluator protocol).
        evaluation_payload: dict[str, Any] | None = None
        if runtime_guard is not None:
            try:
                runtime_guard.validate_final_output(candidate_output)
                evaluation_payload = {"passed": True, "reasons": ["runtime_guard_passed"]}
            except RuntimeSafetyError as exc:
                evaluation_payload = {"passed": False, "reasons": [str(exc)]}
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="EVALUATION_FAILED",
                    message=str(exc),
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    evaluation=evaluation_payload,
                    tool_records=tool_records,
                )
        elif self._evaluator is not None:
            evaluation = self._evaluator.evaluate(task, candidate_output)
            evaluation_payload = {
                "passed": evaluation.passed,
                "reasons": list(evaluation.reasons),
            }
            audit.record(
                "agent.evaluation_completed",
                task_id=task.id,
                trace_id=task.trace_id,
                document_id=document.id if document is not None else None,
                details=evaluation_payload,
            )
            if not evaluation.passed:
                return self._fail(
                    task,
                    agent_state,
                    audit,
                    code="EVALUATION_FAILED",
                    message="; ".join(evaluation.reasons) or "Output failed evaluation.",
                    retryable=False,
                    workflow=workflow_name,
                    plan=plan,
                    evaluation=evaluation_payload,
                    tool_records=tool_records,
                )

        agent_state.set_result(candidate_output)
        agent_state.update_status(TaskStatus.COMPLETED)
        audit.record(
            "agent.task_completed",
            task_id=task.id,
            trace_id=task.trace_id,
            document_id=document.id if document is not None else None,
            details={"workflow": workflow_name, "is_mock": is_mock},
        )
        self._save_checkpoint(task.id, agent_state)

        return self._build_response(
            task=task,
            state=agent_state,
            audit=audit,
            summary=final_summary,
            data=final_data,
            sources=final_sources,
            is_mock=is_mock,
            workflow=workflow_name,
            plan=plan,
            evaluation=evaluation_payload,
            tool_records=tool_records,
        )

    def resume(
        self,
        task: Task,
        document: Document | None,
        checkpoint: dict[str, Any],
        approval: Approval,
        *,
        document_bytes: bytes | None = None,
        role: str | None = None,
        cancel_check: CancelChecker | None = None,
        rag_candidates: list[tuple[RetrievedChunk, list[float]]] | None = None,
        runtime_guard: RuntimeGuard | None = None,
        document_repository: DocumentRepository | None = None,
    ) -> dict[str, Any]:
        """Resume a paused task after a human-in-the-loop approval decision."""
        audit = AgentAuditLogger(
            repository=runtime_guard.audit_repository
            if runtime_guard is not None and self._audit_repository is None
            else self._audit_repository
        )
        state = AgentState.from_checkpoint(checkpoint)

        if (
            state.shared_status != SharedTaskStatus.WAITING_APPROVAL
            or state.pending_approval is None
        ):
            raise ValueError("Checkpoint is not waiting for an approval decision.")

        if state.cancel_requested or (cancel_check is not None and cancel_check(task.id)):
            return self._cancel(task, state, audit, None, state.workflow)

        approval_id_str = str(approval.id)
        if approval_id_str in state.used_approval_ids:
            audit.record(
                "agent.approval_replayed",
                task_id=task.id,
                trace_id=task.trace_id,
                document_id=document.id if document is not None else None,
                details={"approval_id": approval_id_str},
            )
            return self._fail(
                task,
                state,
                audit,
                code="APPROVAL_REPLAYED",
                message="Approval decision has already been used.",
                retryable=False,
                workflow=state.workflow,
            )

        pending = state.pending_approval
        expected_hash = pending["input_hash"]
        expected_arg_hash = pending.get("argument_hash")
        approval_hash = compute_input_hash(approval.tool_name, approval.tool_arguments)
        approval_arg_hash = compute_argument_hash(approval.tool_arguments)
        tool_matches = approval.tool_name == pending.get("tool_name")
        hash_matches = (
            approval_arg_hash == expected_arg_hash
            if expected_arg_hash is not None
            else approval_hash == expected_hash
        )

        if approval.task_id != task.id or not tool_matches or not hash_matches:
            audit.record(
                "agent.approval_mismatch",
                task_id=task.id,
                trace_id=task.trace_id,
                document_id=document.id if document is not None else None,
                details={
                    "expected_hash": expected_hash,
                    "approval_hash": approval_hash,
                },
            )
            return self._fail(
                task,
                state,
                audit,
                code="APPROVAL_MISMATCH",
                message="Approval decision does not match the paused tool call.",
                retryable=False,
                workflow=state.workflow,
            )

        if approval.expires_at is not None and approval.expires_at <= utc_now():
            audit.record(
                "agent.approval_expired",
                task_id=task.id,
                trace_id=task.trace_id,
                document_id=document.id if document is not None else None,
                details={"approval_id": approval_id_str},
            )
            return self._fail(
                task,
                state,
                audit,
                code="APPROVAL_EXPIRED",
                message="Approval decision has expired.",
                retryable=False,
                workflow=state.workflow,
            )

        audit.record(
            "agent.approval_resolved",
            task_id=task.id,
            trace_id=task.trace_id,
            document_id=document.id if document is not None else None,
            actor_id=approval.decided_by,
            details={
                "approval_id": approval_id_str,
                "decision": approval.status.value,
                "input_hash": expected_hash,
            },
        )

        if approval.status != ApprovalStatus.APPROVED:
            return self._fail(
                task,
                state,
                audit,
                code=f"APPROVAL_{approval.status.value}",
                message=f"Tool execution was not approved ({approval.status.value}).",
                retryable=False,
                workflow=state.workflow,
            )

        resume_approval = None

        # Guarded checkpoints must never fall back to legacy approval handling.
        guarded_checkpoint = "execution_step_id" in pending or "workflow" in pending

        if guarded_checkpoint and runtime_guard is None:
            return self._fail(
                task,
                state,
                audit,
                code="RUNTIME_GUARD_REQUIRED",
                message="RuntimeGuard is required to resume this approval.",
                retryable=False,
                workflow=state.workflow,
            )

        if runtime_guard is not None:
            try:
                step_id = UUID(pending["execution_step_id"])
                step_key = f"{pending['step_id']}:{pending['action']}"
                argument_hash = canonical_argument_hash(approval.tool_arguments)

                matches = (
                    pending["id"] == approval_id_str
                    and pending["task_id"] == str(task.id)
                    and state.task_id == str(task.id)
                    and state.task_description == task.request
                    and state.document_id == (str(document.id) if document is not None else None)
                    and state.current_step == step_key
                    and step_key not in state.completed_steps
                    and pending["workflow"] == state.workflow
                    and isinstance(state.workflow, str)
                    and argument_hash == pending["argument_hash"]
                    and approval.decided_by is not None
                    and approval.decided_by != task.owner_id
                    and approval.decided_at is not None
                    and approval.decided_at <= utc_now()
                    and runtime_guard.approval_repository is not None
                    and runtime_guard.task.id == task.id
                    and runtime_guard.user.id == task.owner_id
                )
            except Exception:
                matches = False

            if not matches:
                return self._fail(
                    task,
                    state,
                    audit,
                    code="APPROVAL_MISMATCH",
                    message="Trusted approval binding could not be verified.",
                    retryable=False,
                    workflow=state.workflow,
                )

            resume_approval = _GuardedResumeApproval(
                approval_id=approval.id,
                step_id=step_id,
                step_key=step_key,
                workflow=state.workflow,
                tool_name=approval.tool_name,
                argument_hash=argument_hash,
            )

        state.used_approval_ids.append(approval_id_str)
        state.resume_from_approval()
        self._save_checkpoint(task.id, state)

        return self.execute(
            task,
            document,
            document_bytes=document_bytes,
            role=role,
            state=state,
            approved_hashes=({expected_hash} if runtime_guard is None else None),
            _resume_approval=resume_approval,
            cancel_check=cancel_check,
            rag_candidates=rag_candidates,
            runtime_guard=runtime_guard,
            document_repository=document_repository,
        )

    def _execute_step_with_retry(
        self,
        *,
        call: ToolCall,
        role: str | None,
        executed_hashes: set[str],
        approved_hashes: set[str],
        context: dict[str, Any],
        audit: AgentAuditLogger,
        task: Task,
        document: Document | None,
        runtime_guard: RuntimeGuard | None = None,
        document_repository: DocumentRepository | None = None,
    ):
        spec = self._registry.get(call.tool_name)

        def invoke():
            if runtime_guard is None:
                return self._registry.execute(
                    call,
                    policy_engine=self._policy_engine,
                    role=role,
                    executed_hashes=executed_hashes,
                    approved_hashes=approved_hashes,
                    context=context,
                    prevent_duplicates=self._config.prevent_duplicate_tools,
                )

            validated_input = self._registry.validate_arguments(call.tool_name, call.arguments)
            canonical_args = validated_input.model_dump(mode="json")
            input_hash = compute_input_hash(call.tool_name, canonical_args)
            if self._config.prevent_duplicate_tools and input_hash in executed_hashes:
                raise DuplicateToolCallError(
                    f"Tool '{call.tool_name}' with identical arguments was already executed."
                )

            if role is not None and spec.required_permission is not None:
                perm = self._safety.check_action(role, spec.required_permission)
                if not perm.allowed:
                    raise ToolPolicyDeniedError(perm.reason)

            authorize_resources = build_resource_authorizer(task, document, document_repository)

            def guarded_executor(approved_args: dict[str, Any]) -> dict[str, Any]:
                checked_in = spec.input_schema.model_validate(approved_args)
                raw_out = spec.handler(checked_in, context)
                return self._registry._validate_output(spec, raw_out)

            resume_approval = context.get("resume_approval")

            if resume_approval is not None and (
                resume_approval.tool_name != call.tool_name
                or resume_approval.argument_hash != canonical_argument_hash(canonical_args)
                or resume_approval.workflow != context.get("workflow_name")
            ):
                raise RuntimeSafetyError("Approved tool binding mismatch")

            start = time.perf_counter()
            output = runtime_guard.execute_tool(
                call.model_copy(update={"arguments": canonical_args}),
                executor=guarded_executor,
                authorize_resources=authorize_resources,
                workflow=context.get("workflow_name"),
                requires_approval=spec.requires_approval,
                approval_id=(resume_approval.approval_id if resume_approval is not None else None),
                step_id=(resume_approval.step_id if resume_approval is not None else None),
            )
            duration_ms = (time.perf_counter() - start) * 1000.0
            executed_hashes.add(input_hash)
            return ToolExecutionRecord(
                tool_name=call.tool_name,
                input_hash=input_hash,
                policy_outcome=PolicyOutcome.ALLOW.value,
                policy_reason="Authorized by RuntimeGuard",
                output=output,
                duration_ms=duration_ms,
                safe_to_retry=spec.safe_to_retry,
            )

        if not spec.safe_to_retry or (
            runtime_guard is not None and context.get("resume_approval") is not None
        ):
            return invoke()

        wrapped = retry(self._config.retry_config, safe_to_retry=True)(invoke)
        return wrapped()

    def _save_checkpoint(self, task_id: UUID, state: AgentState) -> None:
        if self._checkpoints is not None:
            snapshot = state.to_checkpoint()
            self._checkpoints.save(task_id, snapshot, snapshot["checkpoint_version"])

    def _fail(
        self,
        task: Task,
        state: AgentState,
        audit: AgentAuditLogger,
        *,
        code: str,
        message: str,
        retryable: bool,
        workflow: str | None = None,
        plan: dict[str, Any] | None = None,
        evaluation: dict[str, Any] | None = None,
        extra_data: dict[str, Any] | None = None,
        tool_records: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if state.status == TaskStatus.RUNNING:
            state.set_error(message)
        elif state.status == TaskStatus.PENDING:
            state.update_status(TaskStatus.RUNNING)
            state.set_error(message)
        audit.record(
            "agent.task_failed",
            task_id=task.id,
            trace_id=task.trace_id,
            document_id=task.document_id,
            details={"code": code, "retryable": retryable},
        )
        self._save_checkpoint(task.id, state)
        error_dict = _safe_error(code, message, task.trace_id, retryable=retryable)
        return self._build_response(
            task=task,
            state=state,
            audit=audit,
            summary=message,
            data=extra_data or {},
            is_mock=False,
            workflow=workflow or state.workflow,
            plan=plan,
            evaluation=evaluation,
            error=error_dict,
            tool_records=tool_records,
        )

    def _cancel(
        self,
        task: Task,
        state: AgentState,
        audit: AgentAuditLogger,
        plan: dict[str, Any] | None,
        workflow: str | None,
    ) -> dict[str, Any]:
        state.mark_cancelled("Task execution cancelled safely.")
        audit.record(
            "agent.task_cancelled",
            task_id=task.id,
            trace_id=task.trace_id,
            document_id=task.document_id,
            details={"completed_steps": list(state.completed_steps)},
        )
        self._save_checkpoint(task.id, state)
        return self._build_response(
            task=task,
            state=state,
            audit=audit,
            summary="Task execution cancelled safely.",
            is_mock=False,
            workflow=workflow or state.workflow,
            plan=plan,
            error=_safe_error(
                "TASK_CANCELLED",
                "Task execution cancelled safely.",
                task.trace_id,
                retryable=False,
            ),
        )

    @staticmethod
    def _build_response(
        *,
        task: Task,
        state: AgentState,
        audit: AgentAuditLogger,
        summary: str,
        data: dict[str, Any] | None = None,
        sources: list[dict[str, Any]] | None = None,
        is_mock: bool = True,
        workflow: str | None = None,
        plan: dict[str, Any] | None = None,
        evaluation: dict[str, Any] | None = None,
        error: dict[str, Any] | None = None,
        pending_approval: dict[str, Any] | None = None,
        tool_records: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        state.audit_events = audit.as_dicts()
        return {
            "task_id": str(task.id),
            "trace_id": task.trace_id,
            "status": state.to_shared_status().value,
            "intent": state.intent,
            "workflow": workflow,
            "answer": summary,
            "summary": summary,
            "data": data or {},
            "sources": sources or [],
            "plan": plan,
            "steps_completed": list(state.completed_steps),
            "tool_calls": tool_records or [],
            "evaluation": evaluation,
            "pending_approval": pending_approval,
            "error": error,
            "is_mock": is_mock,
            "checkpoint_version": state.checkpoint_version,
            "audit_events": state.audit_events,
        }


__all__ = [
    "AgentRunnerConfig",
    "PolicyOutcome",
    "SentinelAgentRunner",
]
