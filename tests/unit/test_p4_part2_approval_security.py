from dataclasses import replace
from threading import Lock
from uuid import uuid4

import pytest

from app.safety.approval_gate import (
    ApprovalSecurityError,
    require_execution_approval,
)
from app.safety.approval_security import (
    ApprovalBinding,
    canonical_argument_hash,
)
from app.safety.permission_checker import Permission
from app.safety.trusted_tool_permissions import resolve_tool_permission


class TestConsumer:
    __test__ = False

    def __init__(self, approval_id, binding):
        self.approval_id = approval_id
        self.binding = binding
        self.consumed = False
        self.lock = Lock()

    def consume(self, approval_id, binding, *, now):
        with self.lock:
            if self.consumed:
                return False

            if approval_id != self.approval_id:
                return False

            if binding != self.binding:
                return False

            self.consumed = True
            return True


def test_canonical_hash_ignores_key_order():
    assert canonical_argument_hash({"a": 1, "b": 2}) == canonical_argument_hash({"b": 2, "a": 1})


def test_modified_arguments_change_hash():
    assert canonical_argument_hash({"amount": 100}) != canonical_argument_hash({"amount": 200})


def test_nonfinite_arguments_rejected():
    with pytest.raises(ValueError):
        canonical_argument_hash({"amount": float("nan")})


@pytest.mark.parametrize(
    "name",
    [
        "document_validator",
        "document_extractor",
        "csv_analyzer",
        "result_validator",
    ],
)
def test_read_only_tools(name):
    assert resolve_tool_permission(name) == Permission.READ_DATA


def test_report_permission():
    assert resolve_tool_permission("report_generator") == Permission.GENERATE_REPORT


def test_unknown_tool_denied():
    assert resolve_tool_permission("unknown_tool") is None


def test_unknown_workflow_denied():
    assert (
        resolve_tool_permission(
            "task_processor",
            workflow="unknown",
        )
        is None
    )


def test_missing_workflow_denied():
    assert resolve_tool_permission("task_processor") is None


def test_document_workflow_permission():
    assert (
        resolve_tool_permission(
            "task_processor",
            workflow="document_qa",
        )
        == Permission.READ_DATA
    )


def test_report_workflow_permission():
    assert (
        resolve_tool_permission(
            "task_processor",
            workflow="report_generation",
        )
        == Permission.GENERATE_REPORT
    )


@pytest.fixture
def approval_context():
    actor_id = uuid4()
    task_id = uuid4()
    approval_id = uuid4()
    arguments = {"document_id": str(uuid4())}

    binding = ApprovalBinding.create(
        actor_id=actor_id,
        task_id=task_id,
        tool_name="report_generator",
        arguments=arguments,
    )

    consumer = TestConsumer(approval_id, binding)

    return {
        "consumer": consumer,
        "approval_id": approval_id,
        "actor_id": actor_id,
        "task_id": task_id,
        "tool_name": "report_generator",
        "arguments": arguments,
    }


def test_valid_approval_consumed(approval_context):
    require_execution_approval(**approval_context)
    assert approval_context["consumer"].consumed


def test_replay_rejected(approval_context):
    require_execution_approval(**approval_context)

    with pytest.raises(ApprovalSecurityError):
        require_execution_approval(**approval_context)


@pytest.mark.parametrize(
    "field",
    ["actor_id", "task_id", "approval_id"],
)
def test_wrong_identity_rejected(approval_context, field):
    approval_context[field] = uuid4()

    with pytest.raises(ApprovalSecurityError):
        require_execution_approval(**approval_context)


def test_wrong_tool_rejected(approval_context):
    approval_context["tool_name"] = "document_extractor"

    with pytest.raises(ApprovalSecurityError):
        require_execution_approval(**approval_context)


def test_changed_resource_rejected(approval_context):
    approval_context["arguments"] = {"document_id": str(uuid4())}

    with pytest.raises(ApprovalSecurityError):
        require_execution_approval(**approval_context)


def test_missing_approval_rejected(approval_context):
    approval_context["approval_id"] = None

    with pytest.raises(ApprovalSecurityError):
        require_execution_approval(**approval_context)


def test_missing_repository_rejected(approval_context):
    approval_context["consumer"] = None

    with pytest.raises(ApprovalSecurityError):
        require_execution_approval(**approval_context)


def test_binding_immutable(approval_context):
    binding = approval_context["consumer"].binding

    changed = replace(binding, task_id=uuid4())

    assert binding != changed
