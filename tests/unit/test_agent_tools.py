import hashlib
from uuid import uuid4

import pytest

from app.core.interfaces import PolicyDecision, PolicyOutcome, ToolCall
from app.core.mocks import MockPolicyEngine
from app.safety.safety_pipeline import SafetyPipeline
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.task import Task, TaskStatus
from app.tools.builtins import analyze_csv_content, build_default_registry
from app.tools.registry import (
    ApprovalRequiredError,
    DuplicateToolCallError,
    InvalidToolArgumentsError,
    InvalidToolOutputError,
    ToolPolicyDeniedError,
    ToolRegistry,
    ToolSpec,
    UnknownToolError,
)
from app.tools.schemas import ReportGeneratorInput, ReportGeneratorOutput, compute_input_hash


class AllowAllPolicy:
    def check(self, call: ToolCall) -> PolicyDecision:
        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="allowed in test")


class NeedsApprovalPolicy:
    def check(self, call: ToolCall) -> PolicyDecision:
        return PolicyDecision(outcome=PolicyOutcome.NEEDS_APPROVAL, reason="human review required")


def make_task_and_doc(content: bytes, content_type: ContentType = ContentType.CSV):
    owner_id = uuid4()
    now = utc_now()
    doc = Document(
        id=uuid4(),
        owner_id=owner_id,
        filename="sales.csv" if content_type == ContentType.CSV else "notes.txt",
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
        document_id=doc.id,
        request="Analyze this file",
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="trace-tools",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )
    return task, doc


def test_default_registry_lists_all_builtin_tools():
    registry = build_default_registry()
    names = {item["name"] for item in registry.list_tools()}
    assert names == {
        "document_validator",
        "document_extractor",
        "csv_analyzer",
        "report_generator",
        "task_processor",
        "result_validator",
    }


def test_registry_rejects_unknown_tool_and_bad_arguments():
    registry = build_default_registry()
    with pytest.raises(UnknownToolError):
        registry.execute(
            ToolCall(task_id=uuid4(), tool_name="no_such_tool", arguments={}),
            policy_engine=AllowAllPolicy(),
        )

    with pytest.raises(InvalidToolArgumentsError):
        registry.execute(
            ToolCall(
                task_id=uuid4(),
                tool_name="document_validator",
                arguments={"document_id": "not-a-uuid", "content_type": "text/csv"},
            ),
            policy_engine=AllowAllPolicy(),
        )


def test_registry_denies_by_default_with_mock_policy_engine():
    registry = build_default_registry()
    task, doc = make_task_and_doc(b"a,b\n1,2\n")
    call = ToolCall(
        task_id=task.id,
        tool_name="document_validator",
        arguments={"document_id": str(doc.id), "content_type": doc.content_type.value},
    )

    with pytest.raises(ToolPolicyDeniedError):
        registry.execute(call, policy_engine=MockPolicyEngine())


def test_registry_raises_approval_required_and_allows_when_preapproved():
    registry = build_default_registry()
    task, doc = make_task_and_doc(b"month,sales\nJan,10\n")
    args = {"document_id": str(doc.id), "content_type": doc.content_type.value}
    call = ToolCall(task_id=task.id, tool_name="document_validator", arguments=args)

    with pytest.raises(ApprovalRequiredError) as exc_info:
        registry.execute(
            call,
            policy_engine=NeedsApprovalPolicy(),
            context={"task": task, "document": doc, "document_bytes": b"month,sales\nJan,10\n"},
        )

    record = registry.execute(
        call,
        policy_engine=NeedsApprovalPolicy(),
        approved_hashes={exc_info.value.input_hash},
        context={"task": task, "document": doc, "document_bytes": b"month,sales\nJan,10\n"},
    )
    assert record.output["valid"] is True
    assert record.output["sha256_verified"] is True


def test_registry_prevents_duplicate_tool_execution():
    registry = build_default_registry()
    task, doc = make_task_and_doc(b"month,sales\nJan,10\n")
    call = ToolCall(
        task_id=task.id,
        tool_name="document_validator",
        arguments={"document_id": str(doc.id), "content_type": doc.content_type.value},
    )
    executed: set[str] = set()
    registry.execute(
        call,
        policy_engine=AllowAllPolicy(),
        executed_hashes=executed,
        context={"task": task, "document": doc, "document_bytes": b"month,sales\nJan,10\n"},
    )

    with pytest.raises(DuplicateToolCallError):
        registry.execute(
            call,
            policy_engine=AllowAllPolicy(),
            executed_hashes=executed,
            context={"task": task, "document": doc, "document_bytes": b"month,sales\nJan,10\n"},
        )


def test_registry_enforces_output_schema():
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="broken_report",
            description="Returns invalid output",
            input_schema=ReportGeneratorInput,
            output_schema=ReportGeneratorOutput,
            handler=lambda payload, ctx: {"bad": "shape"},
        )
    )
    call = ToolCall(
        task_id=uuid4(),
        tool_name="broken_report",
        arguments={"title": "Test", "summary": "Summary"},
    )
    with pytest.raises(InvalidToolOutputError):
        registry.execute(call, policy_engine=AllowAllPolicy())


def test_registry_enforces_role_permission_when_supplied():
    registry = build_default_registry(safety_pipeline=SafetyPipeline())
    task, doc = make_task_and_doc(b"month,sales\nJan,10\n")
    call = ToolCall(
        task_id=task.id,
        tool_name="document_validator",
        arguments={"document_id": str(doc.id), "content_type": doc.content_type.value},
    )

    with pytest.raises(ToolPolicyDeniedError, match="role"):
        registry.execute(
            call,
            policy_engine=AllowAllPolicy(),
            role="unknown_role",
            context={"task": task, "document": doc},
        )


def test_analyze_csv_content_and_report_generator():
    content = b"month,revenue,notes\nJan,100,ok\nFeb,200,\nMar,300,peak\n"
    stats = analyze_csv_content(content)
    assert stats["row_count"] == 3
    assert stats["column_count"] == 3
    assert stats["missing_cells"] == 1
    assert stats["numeric_summary"]["revenue"]["mean"] == 200.0
    assert stats["numeric_summary"]["revenue"]["sum"] == 600.0

    registry = build_default_registry()
    record = registry.execute(
        ToolCall(
            task_id=uuid4(),
            tool_name="report_generator",
            arguments={
                "title": "Q1 Sales",
                "summary": "Revenue grew steadily.",
                "findings": ["Mean revenue was 200.0."],
            },
        ),
        policy_engine=AllowAllPolicy(),
    )
    assert "# Q1 Sales" in record.output["markdown"]
    assert compute_input_hash("a", {"x": 1, "y": 2}) == compute_input_hash("a", {"y": 2, "x": 1})


def test_document_validator_detects_checksum_mismatch():
    registry = build_default_registry()
    task, doc = make_task_and_doc(b"original content", ContentType.TXT)
    record = registry.execute(
        ToolCall(
            task_id=task.id,
            tool_name="document_validator",
            arguments={"document_id": str(doc.id), "content_type": ContentType.TXT.value},
        ),
        policy_engine=AllowAllPolicy(),
        context={"task": task, "document": doc, "document_bytes": b"tampered content"},
    )
    assert record.output["valid"] is False
    assert any("SHA-256" in issue for issue in record.output["issues"])
