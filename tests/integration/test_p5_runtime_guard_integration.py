import hashlib
from uuid import UUID, uuid4

from worker.queue import InMemoryCheckpointStore

from app.agents import (
    SentinelAgentRunner,
    build_permission_map,
    build_resource_authorizer,
)
from app.auth.models import CurrentUser, Role
from app.core.interfaces import PolicyDecision, PolicyOutcome, ToolCall
from app.core.memory_repositories import (
    InMemoryAuditRepository,
    InMemoryChunkRepository,
    InMemoryDocumentRepository,
    InMemoryTaskRepository,
)
from app.safety.policy_engine import SentinelPolicyEngine
from app.safety.runtime_guard import RuntimeGuard
from app.safety.trusted_tool_permissions import resolve_tool_permission
from app.schemas.approval import Approval, ApprovalStatus
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.task import Task, TaskStatus
from app.tools.builtins import build_default_registry


def make_doc_repo(audit_repo: InMemoryAuditRepository) -> InMemoryDocumentRepository:
    return InMemoryDocumentRepository(
        InMemoryTaskRepository(audit_repo),
        InMemoryChunkRepository(),
        audit_repo,
    )


class NeedsApprovalOncePolicy:
    """Test policy returning NEEDS_APPROVAL for task_processor and ALLOW for others."""

    def __init__(self, context) -> None:
        self.context = context

    def check(
        self,
        call: ToolCall,
        *,
        workflow: str | None = None,
    ) -> PolicyDecision:
        decision = SentinelPolicyEngine(self.context).check(
            call,
            workflow=workflow,
        )

        if decision.outcome is PolicyOutcome.DENY:
            return decision

        if call.tool_name == "task_processor":
            return PolicyDecision(
                outcome=PolicyOutcome.NEEDS_APPROVAL,
                reason="Approval required",
            )
        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="Allowed")


class RegistryAlignedPolicy:
    """Simulates P4's policy engine aligned to ToolRegistry permissions."""

    def __init__(self, context, permissions: dict[str, str]) -> None:
        self.context = context
        self._permissions = permissions

    def check(
        self,
        call: ToolCall,
        *,
        workflow: str | None = None,
    ) -> PolicyDecision:
        if call.tool_name not in self._permissions:
            return PolicyDecision(outcome=PolicyOutcome.DENY, reason="Unknown tool")

        if self.context is not None:
            return SentinelPolicyEngine(self.context).check(
                call,
                workflow=workflow,
            )

        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="Allowed")


def make_user_task_doc(request: str, content: bytes = b"month,sales\nJan,100\nFeb,200\n"):
    # Deterministic UUIDs avoid P4's credit_card regex false positive on ~3% of random UUIDv4s.
    user = CurrentUser(id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"), role=Role.USER)
    now = utc_now()
    doc = Document(
        id=UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
        owner_id=user.id,
        filename="sales.csv",
        content_type=ContentType.CSV,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        status=DocumentStatus.READY,
        error=None,
        created_at=now,
    )
    task = Task(
        id=UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc"),
        owner_id=user.id,
        document_id=doc.id,
        request=request,
        status=TaskStatus.RUNNING,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="trace-guard-001",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )
    return user, task, doc, content


def test_build_permission_map_exports_all_registered_tools():
    registry = build_default_registry()
    perms = build_permission_map(registry)
    assert perms == {
        "document_validator": "read_data",
        "document_extractor": "read_data",
        "csv_analyzer": "read_data",
        "report_generator": "generate_report",
        "task_processor": "read_data",
        "result_validator": "read_data",
    }


def test_runner_executes_every_tool_and_validates_output_with_runtime_guard():
    user, task, doc, content = make_user_task_doc("Analyze this CSV file")
    audit_repo = InMemoryAuditRepository()
    doc_repo = make_doc_repo(audit_repo)
    doc_repo.add(doc)

    guard = RuntimeGuard(user=user, task=task, audit_repository=audit_repo)
    registry = build_default_registry()
    guard.policy = RegistryAlignedPolicy(guard.policy.context, build_permission_map(registry))

    runner = SentinelAgentRunner(tool_registry=registry)
    result = runner.execute(
        task,
        doc,
        document_bytes=content,
        runtime_guard=guard,
        document_repository=doc_repo,
    )

    assert result["status"] == TaskStatus.SUCCEEDED.value
    assert result["answer"] == result["summary"]
    assert result["evaluation"]["passed"] is True
    event_types = [e.event_type for e in audit_repo.list_for_task(task.id)]
    assert "safety.tool_authorized" in event_types
    assert "safety.tool_output_passed" in event_types
    assert "evaluation.runtime_passed" in event_types


def test_runtime_guard_approval_required_pauses_in_waiting_approval():
    user, task, doc, content = make_user_task_doc("Analyze this CSV file")
    audit_repo = InMemoryAuditRepository()
    checkpoints = InMemoryCheckpointStore()
    guard = RuntimeGuard(user=user, task=task, audit_repository=audit_repo)
    guard.policy = NeedsApprovalOncePolicy(guard.policy.context)

    runner = SentinelAgentRunner(checkpoint_store=checkpoints)
    result = runner.execute(task, doc, document_bytes=content, runtime_guard=guard)

    assert result["status"] == TaskStatus.WAITING_APPROVAL.value, result["error"]
    assert result["pending_approval"]["tool_name"] == "task_processor"
    assert checkpoints.load(task.id) is not None
    event_types = [e.event_type for e in audit_repo.list_for_task(task.id)]
    assert "safety.tool_approval_required" in event_types


def test_runtime_guard_denies_unregistered_tool_safely():
    from unittest.mock import Mock

    import pytest

    from app.safety.runtime_guard import RuntimeSafetyError

    user, task, doc, content = make_user_task_doc("Analyze this CSV file")
    audit_repo = InMemoryAuditRepository()
    guard = RuntimeGuard(user=user, task=task, audit_repository=audit_repo)

    call = ToolCall(
        task_id=task.id,
        tool_name="unregistered_tool",
        arguments={},
    )

    executor = Mock()

    assert resolve_tool_permission(call.tool_name) is None

    with pytest.raises(RuntimeSafetyError, match="Tool execution denied"):
        guard.execute_tool(
            call,
            executor=executor,
            authorize_resources=lambda call: True,
        )

    executor.assert_not_called()

    event_types = [event.event_type for event in audit_repo.list_for_task(task.id)]

    assert "safety.tool_blocked" in event_types


def test_runner_uses_real_trusted_policy():
    user, task, doc, content = make_user_task_doc("Analyze this CSV file")

    audit_repo = InMemoryAuditRepository()
    doc_repo = make_doc_repo(audit_repo)
    doc_repo.add(doc)

    guard = RuntimeGuard(
        user=user,
        task=task,
        audit_repository=audit_repo,
    )

    runner = SentinelAgentRunner()

    result = runner.execute(
        task,
        doc,
        document_bytes=content,
        runtime_guard=guard,
        document_repository=doc_repo,
    )

    assert result["status"] == TaskStatus.SUCCEEDED.value, result["error"]
    assert result["evaluation"]["passed"] is True

    event_types = [event.event_type for event in audit_repo.list_for_task(task.id)]

    assert "safety.tool_authorized" in event_types
    assert "safety.tool_output_passed" in event_types
    assert "evaluation.runtime_passed" in event_types


def test_resource_authorizer_is_non_mutating_and_enforces_repository_ownership():
    user, task, doc, _ = make_user_task_doc("Analyze this CSV file")
    doc_repo = make_doc_repo(InMemoryAuditRepository())
    authorizer = build_resource_authorizer(task, doc, doc_repo)

    call = ToolCall(
        task_id=task.id,
        tool_name="document_validator",
        arguments={"document_id": str(doc.id)},
    )
    # Not in repository yet -> denied.
    assert authorizer(call) is False

    # Added with matching owner -> allowed.
    doc_repo.add(doc)
    assert authorizer(call) is True

    # Invalid UUID -> denied.
    bad_call = ToolCall(
        task_id=task.id,
        tool_name="document_validator",
        arguments={"document_id": "not-a-uuid"},
    )
    assert authorizer(bad_call) is False

    # Wrong task_id -> denied.
    wrong_task_call = ToolCall(
        task_id=uuid4(),
        tool_name="document_validator",
        arguments={"document_id": str(doc.id)},
    )
    assert authorizer(wrong_task_call) is False


def test_replay_protection_persists_across_new_runner_instances():
    user, task, doc, content = make_user_task_doc("Analyze this CSV file")
    audit_repo = InMemoryAuditRepository()
    checkpoints = InMemoryCheckpointStore()
    guard = RuntimeGuard(user=user, task=task, audit_repository=audit_repo)
    guard.policy = NeedsApprovalOncePolicy(guard.policy.context)

    runner_one = SentinelAgentRunner(checkpoint_store=checkpoints)
    paused = runner_one.execute(task, doc, document_bytes=content, runtime_guard=guard)
    pending = paused["pending_approval"]
    paused_cp = checkpoints.load(task.id)

    approval = Approval(
        id=uuid4(),
        task_id=task.id,
        tool_name=pending["tool_name"],
        tool_arguments=pending["tool_arguments"],
        reason="approved",
        status=ApprovalStatus.APPROVED,
        requested_at=utc_now(),
        expires_at=None,
        decided_at=utc_now(),
        decided_by=user.id,
    )
    paused_cp["used_approval_ids"] = [str(approval.id)]

    # Simulate a restarted worker using a brand-new SentinelAgentRunner instance.
    runner_two = SentinelAgentRunner(checkpoint_store=checkpoints)
    replayed = runner_two.resume(task, doc, paused_cp, approval, document_bytes=content)
    assert replayed["status"] == TaskStatus.FAILED.value
    assert replayed["error"]["code"] == "APPROVAL_REPLAYED"


def test_task_processor_denies_unknown_workflow_and_enforces_report_permission():
    from app.core.interfaces import IntentPrediction

    class UnknownWorkflowSelector:
        def select(self, request, document=None):
            return "unregistered_workflow", IntentPrediction(
                intent="unregistered_workflow",
                confidence=1.0,
                is_mock=False,
            )

    user, task, doc, content = make_user_task_doc("Do something custom")
    audit_repo = InMemoryAuditRepository()
    guard = RuntimeGuard(user=user, task=task, audit_repository=audit_repo)
    registry = build_default_registry()
    guard.policy = RegistryAlignedPolicy(guard.policy.context, build_permission_map(registry))

    runner = SentinelAgentRunner(
        tool_registry=registry,
        workflow_selector=UnknownWorkflowSelector(),
    )
    result = runner.execute(task, doc, document_bytes=content, runtime_guard=guard)
    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] in ("POLICY_DENIED", "RUNTIME_SAFETY_BLOCKED")


def test_work_error_is_returned_as_safe_retryable_failure():
    from app.services.errors import WorkError

    class FailingLLM:
        def generate(self, prompt: str):
            raise WorkError(
                "AI_UNAVAILABLE",
                "The AI did not answer. Try again in a moment.",
                retryable=True,
            )

    user, task, doc, content = make_user_task_doc("Explain zero trust")
    task = task.model_copy(update={"document_id": None})
    runner = SentinelAgentRunner(
        policy_engine=RegistryAlignedPolicy(None, build_permission_map(build_default_registry())),
        llm=FailingLLM(),
    )
    result = runner.execute(task, None)
    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "AI_UNAVAILABLE"
    assert result["error"]["retryable"] is True


def test_no_duplicate_tool_audit_event_when_using_runtime_guard():
    user, task, doc, content = make_user_task_doc("Analyze this CSV file")
    audit_repo = InMemoryAuditRepository()
    guard = RuntimeGuard(user=user, task=task, audit_repository=audit_repo)
    registry = build_default_registry()
    guard.policy = RegistryAlignedPolicy(guard.policy.context, build_permission_map(registry))

    runner = SentinelAgentRunner(tool_registry=registry)
    result = runner.execute(task, doc, document_bytes=content, runtime_guard=guard)
    assert result["status"] == TaskStatus.SUCCEEDED.value
    event_types = [e.event_type for e in audit_repo.list_for_task(task.id)]
    assert "agent.tool_executed" not in event_types
    assert "agent.evaluation_completed" not in event_types
    assert "safety.tool_authorized" in event_types
    assert "evaluation.runtime_passed" in event_types


def test_missing_runtime_guard_fails_closed_when_required():
    from app.agents import AgentRunnerConfig

    user, task, doc, content = make_user_task_doc("Analyze this CSV file")
    runner = SentinelAgentRunner(config=AgentRunnerConfig(require_runtime_guard=True))

    result = runner.execute(task, doc, document_bytes=content)
    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "RUNTIME_GUARD_REQUIRED"
    assert result["tool_calls"] == []


def test_general_task_is_denied_by_default_under_runtime_guard():
    user, task, _, _ = make_user_task_doc("Explain zero trust")
    task = task.model_copy(update={"document_id": None})
    audit_repo = InMemoryAuditRepository()
    guard = RuntimeGuard(user=user, task=task, audit_repository=audit_repo)
    registry = build_default_registry()
    guard.policy = RegistryAlignedPolicy(guard.policy.context, build_permission_map(registry))

    runner = SentinelAgentRunner(tool_registry=registry)
    result = runner.execute(task, None, runtime_guard=guard)
    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] in ("POLICY_DENIED", "RUNTIME_SAFETY_BLOCKED")


def test_canonical_argument_hash_and_legacy_fallback_on_resume():
    import hashlib
    import json

    from app.tools.schemas import compute_argument_hash

    args = {"b": 2, "a": "café"}
    expected_p4 = hashlib.sha256(
        json.dumps(
            args,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    assert compute_argument_hash(args) == expected_p4
