"""Security tests for the RuntimeGuard approval boundary."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.safety.approval_security import canonical_argument_hash
from app.safety.execution_approval import ExecutionApproval
from app.safety.runtime_guard import (
    ApprovalRequiredError,
    RuntimeGuard,
    RuntimeSafetyError,
)


class ApprovalStore:
    """Test double only; not a persistent approval repository."""

    def __init__(self):
        self.expected = None
        self.consumed = False
        self.calls = []
        self.unavailable = False

    def consume_authorized(self, approval):
        self.calls.append(approval)

        if self.unavailable:
            raise RuntimeError("Repository unavailable")

        if self.consumed or approval != self.expected:
            return False

        self.consumed = True
        return True


@pytest.fixture
def approval_store():
    return ApprovalStore()


@pytest.fixture
def runtime_case(approval_store, monkeypatch):
    from app.safety import runtime_guard as runtime

    actor_id = uuid4()
    task_id = uuid4()
    approval_id = uuid4()
    step_id = uuid4()
    arguments = {"document_id": str(uuid4())}

    guard = RuntimeGuard.__new__(RuntimeGuard)

    guard.user = SimpleNamespace(id=actor_id)
    guard.task = SimpleNamespace(id=task_id)
    guard.approval_repository = approval_store

    monkeypatch.setattr(guard, "check_input", Mock())
    monkeypatch.setattr(guard, "_audit", Mock())

    decision = SimpleNamespace(outcome=runtime.PolicyOutcome.NEEDS_APPROVAL)

    monkeypatch.setattr(
        guard,
        "_check_policy",
        Mock(return_value=decision),
    )

    call = runtime.ToolCall(
        task_id=task_id,
        tool_name="read_data",
        arguments=arguments,
    )

    approval_store.expected = ExecutionApproval(
        approval_id=approval_id,
        actor_id=actor_id,
        task_id=task_id,
        step_id=step_id,
        tool_name="read_data",
        argument_hash=canonical_argument_hash(arguments),
    )

    return SimpleNamespace(
        guard=guard,
        call=call,
        store=approval_store,
        approval_id=approval_id,
        step_id=step_id,
        executor=Mock(return_value={"success": True}),
        authorize=Mock(return_value=True),
    )


def execute(case, **overrides):
    options = {
        "executor": case.executor,
        "authorize_resources": case.authorize,
        "approval_id": case.approval_id,
        "step_id": case.step_id,
    }

    options.update(overrides)

    return case.guard.execute_tool(case.call, **options)


def test_valid_approval_executes_tool(runtime_case):
    result = execute(runtime_case)

    assert result == {"success": True}
    assert runtime_case.store.consumed
    runtime_case.executor.assert_called_once()


@pytest.mark.parametrize("field", ["approval_id", "step_id"])
def test_missing_approval_binding_blocks_execution(runtime_case, field):
    with pytest.raises(ApprovalRequiredError):
        execute(runtime_case, **{field: None})

    runtime_case.executor.assert_not_called()
    assert not runtime_case.store.consumed


@pytest.mark.parametrize("field", ["approval_id", "step_id"])
def test_wrong_approval_binding_blocks_execution(runtime_case, field):
    with pytest.raises(RuntimeSafetyError):
        execute(runtime_case, **{field: uuid4()})

    runtime_case.executor.assert_not_called()
    assert not runtime_case.store.consumed


def test_missing_repository_fails_closed(runtime_case):
    runtime_case.guard.approval_repository = None

    with pytest.raises(ApprovalRequiredError):
        execute(runtime_case)

    runtime_case.executor.assert_not_called()


def test_repository_failure_fails_closed(runtime_case):
    runtime_case.store.unavailable = True

    with pytest.raises(RuntimeSafetyError):
        execute(runtime_case)

    runtime_case.executor.assert_not_called()


def test_replayed_approval_cannot_execute_again(runtime_case):
    execute(runtime_case)

    with pytest.raises(RuntimeSafetyError):
        execute(runtime_case)

    assert runtime_case.executor.call_count == 1


def test_wrong_actor_blocks_execution(runtime_case):
    runtime_case.guard.user.id = uuid4()

    with pytest.raises(RuntimeSafetyError):
        execute(runtime_case)

    runtime_case.executor.assert_not_called()


def test_modified_arguments_block_execution(runtime_case):
    runtime_case.call = runtime_case.call.model_copy(
        update={"arguments": {"document_id": str(uuid4())}}
    )

    with pytest.raises(RuntimeSafetyError):
        execute(runtime_case)

    runtime_case.executor.assert_not_called()


def test_resource_denial_prevents_execution(runtime_case):
    runtime_case.authorize.return_value = False

    with pytest.raises(RuntimeSafetyError):
        execute(runtime_case)

    runtime_case.executor.assert_not_called()
    assert not runtime_case.store.consumed


def test_non_boolean_repository_result_is_rejected(runtime_case, monkeypatch):
    monkeypatch.setattr(
        runtime_case.store,
        "consume_authorized",
        Mock(return_value=1),
    )

    with pytest.raises(RuntimeSafetyError):
        execute(runtime_case)

    runtime_case.executor.assert_not_called()
