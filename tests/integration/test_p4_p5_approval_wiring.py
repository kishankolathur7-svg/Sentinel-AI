"""P4-P5 guarded approval integration security tests."""

import hashlib
from copy import deepcopy
from datetime import timedelta
from threading import Lock
from uuid import UUID, uuid4

import pytest
from worker.queue import InMemoryCheckpointStore

from app.agents import (
    SentinelAgentRunner,
)
from app.auth.models import CurrentUser, Role
from app.core.interfaces import PolicyDecision, PolicyOutcome, ToolCall
from app.core.memory_repositories import (
    InMemoryAuditRepository,
    InMemoryChunkRepository,
    InMemoryDocumentRepository,
    InMemoryTaskRepository,
)
from app.safety.execution_approval import ExecutionApproval
from app.safety.policy_engine import SentinelPolicyEngine
from app.safety.runtime_guard import RuntimeGuard
from app.schemas.approval import Approval, ApprovalStatus
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.task import Task, TaskStatus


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


class TestOnlyApprovalRepository:
    """Single-process fake; never a production approval repository."""

    __test__ = False

    def __init__(self):
        self.expected = None
        self.consumed = set()
        self.calls = []
        self.reject = False
        self.raise_error = False
        self.lock = Lock()

    def consume_authorized(self, approval: ExecutionApproval) -> bool:
        with self.lock:
            self.calls.append(approval)

            if self.raise_error:
                raise RuntimeError("Simulated repository failure")

            if self.reject or approval != self.expected or approval.approval_id in self.consumed:
                return False

            self.consumed.add(approval.approval_id)
            return True


@pytest.fixture
def paused_execution():
    user, task, doc, content = make_user_task_doc("Analyze this CSV file")

    audit = InMemoryAuditRepository()
    documents = make_doc_repo(audit)
    documents.add(doc)

    checkpoints = InMemoryCheckpointStore()
    repository = TestOnlyApprovalRepository()

    guard = RuntimeGuard(
        user=user,
        task=task,
        audit_repository=audit,
        approval_repository=repository,
    )
    guard.policy = NeedsApprovalOncePolicy(guard.policy.context)

    runner = SentinelAgentRunner(
        checkpoint_store=checkpoints,
    )

    paused = runner.execute(
        task,
        doc,
        document_bytes=content,
        runtime_guard=guard,
        document_repository=documents,
    )

    assert paused["status"] == TaskStatus.WAITING_APPROVAL.value
    pending = paused["pending_approval"]
    checkpoint = checkpoints.load(task.id)

    assert checkpoint is not None
    assert repository.calls == []

    now = utc_now()

    approval = Approval(
        id=UUID(pending["id"]),
        task_id=task.id,
        tool_name=pending["tool_name"],
        tool_arguments=pending["tool_arguments"],
        reason="Approved for integration testing",
        status=ApprovalStatus.APPROVED,
        requested_at=now,
        expires_at=now + timedelta(minutes=10),
        decided_at=now,
        decided_by=uuid4(),
    )

    repository.expected = ExecutionApproval(
        approval_id=approval.id,
        actor_id=user.id,
        task_id=task.id,
        step_id=UUID(pending["execution_step_id"]),
        tool_name=pending["tool_name"],
        argument_hash=pending["argument_hash"],
    )

    return {
        "user": user,
        "task": task,
        "doc": doc,
        "content": content,
        "audit": audit,
        "documents": documents,
        "repository": repository,
        "guard": guard,
        "checkpoint": checkpoint,
        "approval": approval,
    }


def resume(env, *, approval=None, checkpoint=None, runner=None):
    runner = runner or SentinelAgentRunner()

    return runner.resume(
        env["task"],
        env["doc"],
        deepcopy(checkpoint if checkpoint is not None else env["checkpoint"]),
        approval if approval is not None else env["approval"],
        document_bytes=env["content"],
        runtime_guard=env["guard"],
        document_repository=env["documents"],
    )


def consumed_events(env):
    return [
        event
        for event in env["audit"].list_for_task(env["task"].id)
        if event.event_type == "safety.tool_approval_consumed"
    ]


def test_valid_approval_resumes_and_consumes_exact_binding(paused_execution):
    env = paused_execution
    result = resume(env)

    assert result["status"] == TaskStatus.SUCCEEDED.value, result["error"]
    assert result["evaluation"]["passed"] is True
    assert env["repository"].calls == [env["repository"].expected]
    assert env["repository"].consumed == {env["approval"].id}
    assert len(consumed_events(env)) == 1

    assert [call["tool_name"] for call in result["tool_calls"]] == [
        "task_processor",
        "result_validator",
    ]


@pytest.mark.parametrize(
    "change",
    [
        "approval_id",
        "task_id",
        "tool_name",
        "arguments",
        "self_approval",
        "missing_approver",
        "missing_decision_time",
        "future_decision",
        "expired",
        "rejected",
    ],
)
def test_invalid_approval_never_consumed(paused_execution, change):
    env = paused_execution
    updates = {
        "approval_id": {"id": uuid4()},
        "task_id": {"task_id": uuid4()},
        "tool_name": {"tool_name": "report_generator"},
        "arguments": {"tool_arguments": {"request": "Different request"}},
        "self_approval": {"decided_by": env["user"].id},
        "missing_approver": {"decided_by": None},
        "missing_decision_time": {"decided_at": None},
        "future_decision": {"decided_at": utc_now() + timedelta(hours=1)},
        "expired": {"expires_at": utc_now() - timedelta(minutes=1)},
        "rejected": {"status": ApprovalStatus.REJECTED},
    }

    approval = env["approval"].model_copy(update=updates[change])
    result = resume(env, approval=approval)

    assert result["status"] == TaskStatus.FAILED.value
    assert result["tool_calls"] == []
    assert env["repository"].calls == []
    assert consumed_events(env) == []


@pytest.mark.parametrize(
    "change",
    [
        "step_uuid",
        "step_number",
        "action",
        "workflow",
        "current_step",
        "completed_step",
        "checkpoint_task",
        "missing_step_uuid",
    ],
)
def test_changed_checkpoint_binding_is_rejected(paused_execution, change):
    env = paused_execution
    checkpoint = deepcopy(env["checkpoint"])
    pending = checkpoint["pending_approval"]

    if change == "step_uuid":
        pending["execution_step_id"] = str(uuid4())
    elif change == "step_number":
        pending["step_id"] += 1
    elif change == "action":
        pending["action"] = "different_action"
    elif change == "workflow":
        pending["workflow"] = "report_generation"
    elif change == "current_step":
        checkpoint["current_step"] = "999:unknown"
    elif change == "completed_step":
        checkpoint["completed_steps"].append(checkpoint["current_step"])
    elif change == "checkpoint_task":
        checkpoint["task_id"] = str(uuid4())
    elif change == "missing_step_uuid":
        pending.pop("execution_step_id")

    result = resume(env, checkpoint=checkpoint)

    assert result["status"] == TaskStatus.FAILED.value
    assert result["tool_calls"] == []
    assert env["repository"].calls == []
    assert consumed_events(env) == []


@pytest.mark.parametrize(
    "failure",
    ["missing", "rejected", "exception"],
)
def test_repository_failure_blocks_execution(paused_execution, failure):
    env = paused_execution

    if failure == "missing":
        env["guard"].approval_repository = None
    elif failure == "rejected":
        env["repository"].reject = True
    elif failure == "exception":
        env["repository"].raise_error = True

    result = resume(env)

    assert result["status"] == TaskStatus.FAILED.value
    assert result["tool_calls"] == []
    assert env["repository"].consumed == set()
    assert consumed_events(env) == []


def test_checkpoint_replay_is_rejected_before_consumption(paused_execution):
    env = paused_execution
    checkpoint = deepcopy(env["checkpoint"])
    checkpoint["used_approval_ids"] = [str(env["approval"].id)]

    result = resume(env, checkpoint=checkpoint)

    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "APPROVAL_REPLAYED"
    assert env["repository"].calls == []


def test_stale_checkpoint_cannot_reuse_consumed_approval(paused_execution):
    env = paused_execution

    first = resume(env)
    assert first["status"] == TaskStatus.SUCCEEDED.value, first["error"]

    second = resume(env)

    assert second["status"] == TaskStatus.FAILED.value
    assert second["tool_calls"] == []
    assert len(env["repository"].calls) == 2
    assert len(env["repository"].consumed) == 1
    assert len(consumed_events(env)) == 1


def test_changed_repository_binding_blocks_execution(paused_execution):
    env = paused_execution
    expected = env["repository"].expected

    env["repository"].expected = ExecutionApproval(
        approval_id=expected.approval_id,
        actor_id=expected.actor_id,
        task_id=expected.task_id,
        step_id=uuid4(),
        tool_name=expected.tool_name,
        argument_hash=expected.argument_hash,
    )

    result = resume(env)

    assert result["status"] == TaskStatus.FAILED.value
    assert result["tool_calls"] == []
    assert len(env["repository"].calls) == 1
    assert env["repository"].consumed == set()


def test_changed_workflow_selection_blocks_resume(paused_execution):
    env = paused_execution

    class ChangedSelector:
        def select(self, request, document=None):
            return "report_generation", None

    runner = SentinelAgentRunner(
        workflow_selector=ChangedSelector(),
    )

    result = resume(env, runner=runner)

    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "APPROVAL_MISMATCH"
    assert env["repository"].calls == []


@pytest.mark.parametrize(
    "missing_marker",
    [None, "execution_step_id", "workflow"],
)
def test_guarded_checkpoint_cannot_resume_without_runtime_guard(
    paused_execution,
    missing_marker,
):
    env = paused_execution
    checkpoint = deepcopy(env["checkpoint"])

    if missing_marker is not None:
        checkpoint["pending_approval"].pop(missing_marker)

    runner = SentinelAgentRunner()

    result = runner.resume(
        env["task"],
        env["doc"],
        checkpoint,
        env["approval"],
        document_bytes=env["content"],
        runtime_guard=None,
        document_repository=env["documents"],
    )

    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "RUNTIME_GUARD_REQUIRED"
    assert result["tool_calls"] == []
    assert env["repository"].calls == []
    assert env["repository"].consumed == set()
    assert consumed_events(env) == []
