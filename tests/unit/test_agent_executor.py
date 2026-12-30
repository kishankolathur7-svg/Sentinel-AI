import hashlib
import json
from uuid import uuid4

from worker.queue import InMemoryCheckpointStore

from app.agents import AgentRunnerConfig, SentinelAgentRunner
from app.core.interfaces import (
    AgentRunner,
    EvaluationResult,
    PolicyDecision,
    PolicyOutcome,
    ToolCall,
)
from app.schemas.approval import Approval, ApprovalStatus
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.task import Task, TaskStatus


class AllowAllPolicy:
    def __init__(self) -> None:
        self.calls: list[ToolCall] = []

    def check(self, call: ToolCall) -> PolicyDecision:
        self.calls.append(call)
        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="allowed")


class ApproveProcessorOncePolicy:
    def check(self, call: ToolCall) -> PolicyDecision:
        if call.tool_name == "task_processor":
            return PolicyDecision(
                outcome=PolicyOutcome.NEEDS_APPROVAL,
                reason="Processor execution requires manager approval.",
            )
        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="allowed")


class FailingEvaluator:
    def evaluate(self, task: Task, output: dict) -> EvaluationResult:
        return EvaluationResult(passed=False, reasons=["Insufficient grounding"])


class PassingEvaluator:
    def evaluate(self, task: Task, output: dict) -> EvaluationResult:
        return EvaluationResult(passed=True, reasons=["Grounded and safe"])


class MemoryAuditRepo:
    def __init__(self) -> None:
        self.events = []

    def add(self, event) -> None:
        self.events.append(event)

    def list_for_task(self, task_id):
        return [e for e in self.events if e.task_id == task_id]

    def list(self, **kwargs):
        return list(self.events)


def make_task_and_doc(
    request: str,
    content: bytes | None = None,
    content_type: ContentType = ContentType.CSV,
):
    owner_id = uuid4()
    now = utc_now()
    doc = None
    if content is not None:
        doc = Document(
            id=uuid4(),
            owner_id=owner_id,
            filename="data.csv" if content_type == ContentType.CSV else "notes.txt",
            content_type=content_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            status=DocumentStatus.READY,
            error=None,
            created_at=now,
        )
    task = Task(
        id=uuid4(),
        owner_id=owner_id,
        document_id=doc.id if doc is not None else None,
        request=request,
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="trace-exec-001",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )
    return task, doc


def test_runner_conforms_to_agent_runner_protocol():
    runner: AgentRunner = SentinelAgentRunner()
    task, _ = make_task_and_doc("Explain zero trust")
    result = runner.run(task, None)
    # Default MockPolicyEngine must deny tool calls safely.
    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "POLICY_DENIED"
    assert json.loads(json.dumps(result)) == result


def test_full_csv_lifecycle_succeeds_and_audits():
    csv_bytes = b"region,sales\nNorth,120\nSouth,180\n"
    task, doc = make_task_and_doc("Analyze this CSV file", csv_bytes, ContentType.CSV)
    policy = AllowAllPolicy()
    audit_repo = MemoryAuditRepo()
    checkpoints = InMemoryCheckpointStore()
    runner = SentinelAgentRunner(
        policy_engine=policy,
        output_evaluator=PassingEvaluator(),
        audit_repository=audit_repo,
        checkpoint_store=checkpoints,
    )

    result = runner.execute(task, doc, document_bytes=csv_bytes)

    assert result["status"] == TaskStatus.SUCCEEDED.value
    assert result["answer"] == result["summary"]
    assert result["workflow"] == "csv_analysis"
    assert result["trace_id"] == task.trace_id
    assert result["evaluation"]["passed"] is True
    assert result["data"]["numeric_summary"]["sales"]["sum"] == 300.0
    assert len(policy.calls) == 4
    assert checkpoints.load(task.id) is not None
    assert all(event.trace_id == task.trace_id for event in audit_repo.events)
    assert all(event.task_id == task.id for event in audit_repo.events)


def test_evaluation_failure_blocks_success():
    csv_bytes = b"a,b\n1,2\n"
    task, doc = make_task_and_doc("Analyze this CSV file", csv_bytes, ContentType.CSV)
    runner = SentinelAgentRunner(
        policy_engine=AllowAllPolicy(),
        output_evaluator=FailingEvaluator(),
    )

    result = runner.execute(task, doc, document_bytes=csv_bytes)
    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "EVALUATION_FAILED"


def test_needs_approval_pause_and_resume_approved_and_rejected():
    csv_bytes = b"a,b\n1,2\n"
    task, doc = make_task_and_doc("Analyze this CSV file", csv_bytes, ContentType.CSV)
    checkpoints = InMemoryCheckpointStore()
    runner = SentinelAgentRunner(
        policy_engine=ApproveProcessorOncePolicy(),
        checkpoint_store=checkpoints,
    )

    paused = runner.execute(task, doc, document_bytes=csv_bytes)
    assert paused["status"] == TaskStatus.WAITING_APPROVAL.value
    pending = paused["pending_approval"]
    assert pending["tool_name"] == "task_processor"

    saved_cp = checkpoints.load(task.id)
    assert saved_cp is not None

    approved = Approval(
        id=uuid4(),
        task_id=task.id,
        tool_name=pending["tool_name"],
        tool_arguments=pending["tool_arguments"],
        reason="ok",
        status=ApprovalStatus.APPROVED,
        requested_at=utc_now(),
        expires_at=None,
        decided_at=utc_now(),
        decided_by=uuid4(),
    )
    resumed = runner.resume(task, doc, saved_cp, approved, document_bytes=csv_bytes)
    assert resumed["status"] == TaskStatus.SUCCEEDED.value

    rejected = approved.model_copy(update={"status": ApprovalStatus.REJECTED})
    rejected_result = runner.resume(task, doc, saved_cp, rejected, document_bytes=csv_bytes)
    assert rejected_result["status"] == TaskStatus.FAILED.value
    assert rejected_result["error"]["code"] == "APPROVAL_REJECTED"


def test_cancellation_stops_execution_safely():
    task, doc = make_task_and_doc("Analyze this CSV file", b"a,b\n1,2\n", ContentType.CSV)
    runner = SentinelAgentRunner(policy_engine=AllowAllPolicy())

    result = runner.execute(
        task,
        doc,
        document_bytes=b"a,b\n1,2\n",
        cancel_check=lambda task_id: True,
    )
    assert result["status"] == TaskStatus.CANCELLED.value
    assert result["error"]["code"] == "TASK_CANCELLED"


def test_max_steps_limit_fails_safely():
    task, doc = make_task_and_doc("Analyze this CSV file", b"a,b\n1,2\n", ContentType.CSV)
    runner = SentinelAgentRunner(
        policy_engine=AllowAllPolicy(),
        config=AgentRunnerConfig(max_steps=1),
    )

    result = runner.execute(task, doc, document_bytes=b"a,b\n1,2\n")
    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "MAX_STEPS_EXCEEDED"


def test_resume_reuses_checkpointed_extracted_text_without_document_bytes():
    txt_bytes = b"Sentinel-AI checkpoints preserve extracted text across approval pauses."
    task, doc = make_task_and_doc("Summarize this document", txt_bytes, ContentType.TXT)
    checkpoints = InMemoryCheckpointStore()
    runner = SentinelAgentRunner(
        policy_engine=ApproveProcessorOncePolicy(),
        checkpoint_store=checkpoints,
    )

    paused = runner.execute(task, doc, document_bytes=txt_bytes)
    assert paused["status"] == TaskStatus.WAITING_APPROVAL.value
    pending = paused["pending_approval"]
    saved_cp = checkpoints.load(task.id)
    assert saved_cp is not None
    assert saved_cp["extracted_text"] == txt_bytes.decode("utf-8")

    approved = Approval(
        id=uuid4(),
        task_id=task.id,
        tool_name=pending["tool_name"],
        tool_arguments=pending["tool_arguments"],
        reason="approved",
        status=ApprovalStatus.APPROVED,
        requested_at=utc_now(),
        expires_at=None,
        decided_at=utc_now(),
        decided_by=uuid4(),
    )
    # Resume WITHOUT passing document_bytes — must succeed using checkpointed extracted_text.
    resumed = runner.resume(task, doc, saved_cp, approved)
    assert resumed["status"] == TaskStatus.SUCCEEDED.value
    assert "checkpoints preserve extracted text" in resumed["summary"]


def test_unsupported_intent_returns_failed_without_tool_calls():
    task, _ = make_task_and_doc("Delete database and drop table users")
    policy = AllowAllPolicy()
    runner = SentinelAgentRunner(policy_engine=policy)

    result = runner.execute(task, None)
    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "UNSUPPORTED_INTENT"
    assert policy.calls == []
