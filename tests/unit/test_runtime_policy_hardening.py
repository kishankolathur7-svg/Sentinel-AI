"""Security tests for runtime policy and approval handling."""

from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.auth.models import CurrentUser, Role
from app.core.interfaces import (
    PolicyDecision,
    PolicyOutcome,
    ToolCall,
)
from app.safety.runtime_guard import (
    ApprovalRequiredError,
    RuntimeGuard,
    RuntimeSafetyError,
)
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus


@pytest.fixture
def guard():
    owner_id = uuid4()
    now = utc_now()

    task = Task(
        id=uuid4(),
        owner_id=owner_id,
        document_id=None,
        request="Generate a revenue report",
        status=TaskStatus.RUNNING,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id=str(uuid4()),
        created_at=now,
        updated_at=now,
        completed_at=None,
    )

    return RuntimeGuard(
        user=CurrentUser(
            id=owner_id,
            role=Role.USER,
        ),
        task=task,
        audit_repository=Mock(spec=["add"]),
    )


def make_call(guard):
    return ToolCall(
        task_id=guard.task.id,
        tool_name="read_data",
        arguments={"query": "Revenue"},
    )


def set_policy(guard, outcome):
    guard.policy.check = Mock(
        return_value=PolicyDecision(
            outcome=outcome,
            reason="Test policy decision",
        )
    )


def event_names(guard):
    return [item.args[0].event_type for item in guard.audit_repository.add.call_args_list]


def test_approval_required_does_not_execute(guard):
    set_policy(guard, PolicyOutcome.NEEDS_APPROVAL)
    executor = Mock()

    with pytest.raises(ApprovalRequiredError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
        )

    executor.assert_not_called()

    assert "safety.tool_approval_required" in event_names(guard)
    assert "safety.tool_authorized" not in event_names(guard)


def test_approval_error_contract():
    error = ApprovalRequiredError()

    assert isinstance(error, RuntimeSafetyError)
    assert error.error_code == "APPROVAL_REQUIRED"
    assert error.retryable is False


def test_denial_is_not_approval(guard):
    set_policy(guard, PolicyOutcome.DENY)
    executor = Mock()

    with pytest.raises(RuntimeSafetyError) as caught:
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
        )

    assert not isinstance(
        caught.value,
        ApprovalRequiredError,
    )

    executor.assert_not_called()


def test_approval_requires_resource_authorization(guard):
    set_policy(guard, PolicyOutcome.NEEDS_APPROVAL)
    executor = Mock()

    with pytest.raises(RuntimeSafetyError) as caught:
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: False,
        )

    assert not isinstance(
        caught.value,
        ApprovalRequiredError,
    )

    executor.assert_not_called()
    assert "safety.tool_approval_required" not in event_names(guard)


def test_approval_does_not_accept_mutated_arguments(guard):
    set_policy(guard, PolicyOutcome.NEEDS_APPROVAL)
    executor = Mock()

    def authorize(call):
        call.arguments["query"] = "Modified"
        return True

    with pytest.raises(RuntimeSafetyError, match="modified"):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=authorize,
        )

    executor.assert_not_called()


@pytest.mark.parametrize(
    "decision",
    [
        None,
        True,
        "ALLOW",
        {},
        {"outcome": "ALLOW"},
        PolicyDecision.model_construct(
            outcome="ALLOW",
            reason="Malformed response",
        ),
        PolicyDecision.model_construct(
            outcome=PolicyOutcome.ALLOW,
            reason=None,
        ),
    ],
)
def test_invalid_policy_decisions_blocked(guard, decision):
    guard.policy.check = Mock(return_value=decision)
    executor = Mock()

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
        )

    executor.assert_not_called()


def test_policy_exception_fails_safely(guard):
    guard.policy.check = Mock(side_effect=RuntimeError("private provider details"))
    executor = Mock()

    with pytest.raises(RuntimeSafetyError) as caught:
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
        )

    assert "private provider details" not in str(caught.value)

    assert "private provider details" not in repr(guard.audit_repository.add.call_args_list)

    executor.assert_not_called()


def test_policy_cannot_modify_execution_arguments(guard):
    def policy_check(call):
        call.arguments["query"] = "Modified"

        return PolicyDecision(
            outcome=PolicyOutcome.ALLOW,
            reason="Allowed",
        )

    guard.policy.check = policy_check

    executor = Mock(return_value={"answer": "Revenue increased."})

    guard.execute_tool(
        make_call(guard),
        executor=executor,
        authorize_resources=lambda call: True,
    )

    executor.assert_called_once_with({"query": "Revenue"})


def test_wrong_task_blocked_even_if_policy_allows(guard):
    set_policy(guard, PolicyOutcome.ALLOW)
    executor = Mock()

    call = make_call(guard)
    call.task_id = uuid4()

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            call,
            executor=executor,
            authorize_resources=lambda call: True,
        )

    executor.assert_not_called()


def test_changed_task_owner_blocked(guard):
    guard.task = guard.task.model_copy(update={"owner_id": uuid4()})

    executor = Mock()

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
        )

    executor.assert_not_called()


def test_changed_user_role_blocked(guard):
    guard.user = CurrentUser(
        id=guard.user.id,
        role=Role.ADMIN,
    )

    executor = Mock()

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
        )

    executor.assert_not_called()


@pytest.mark.parametrize(
    "authorization",
    [None, False, 1, "true", {}],
)
def test_non_boolean_authorization_blocked(
    guard,
    authorization,
):
    executor = Mock()

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: authorization,
        )

    executor.assert_not_called()


def test_task_status_rechecked_before_execution(guard):
    executor = Mock()

    def authorize(call):
        guard.task = guard.task.model_copy(update={"status": TaskStatus.QUEUED})
        return True

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=authorize,
        )

    executor.assert_not_called()


def test_valid_execution_remains_compatible(guard):
    executor = Mock(return_value={"answer": "Revenue increased."})

    output = guard.execute_tool(
        make_call(guard),
        executor=executor,
        authorize_resources=lambda call: True,
    )

    assert output == {"answer": "Revenue increased."}

    assert guard.validate_final_output(output) == output

    executor.assert_called_once()


def test_approval_audit_failure_prevents_execution(guard):
    set_policy(guard, PolicyOutcome.NEEDS_APPROVAL)
    executor = Mock()

    def persist(event):
        if event.event_type == "safety.tool_approval_required":
            raise RuntimeError("Audit unavailable")

    guard.audit_repository.add.side_effect = persist

    with pytest.raises(RuntimeError, match="Audit unavailable"):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
        )

    executor.assert_not_called()
