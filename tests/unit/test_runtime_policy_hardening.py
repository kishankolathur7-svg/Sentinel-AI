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


@pytest.fixture
def execution_approval(guard):
    from app.safety.approval_security import canonical_argument_hash
    from app.safety.execution_approval import ExecutionApproval

    call = make_call(guard)
    approval = ExecutionApproval(
        approval_id=uuid4(),
        actor_id=guard.user.id,
        task_id=guard.task.id,
        step_id=uuid4(),
        tool_name=call.tool_name,
        argument_hash=canonical_argument_hash(call.arguments),
    )

    consumed = set()

    def consume(binding):
        if binding != approval or binding.approval_id in consumed:
            return False
        consumed.add(binding.approval_id)
        return True

    guard.approval_repository = Mock(spec=["consume_authorized"])
    guard.approval_repository.consume_authorized.side_effect = consume

    set_policy(guard, PolicyOutcome.NEEDS_APPROVAL)

    return approval


def test_p4_runtime_valid_approval(guard, execution_approval):
    approval = execution_approval
    executor = Mock(return_value={"answer": "Revenue report ready."})

    result = guard.execute_tool(
        make_call(guard),
        executor=executor,
        authorize_resources=lambda call: True,
        approval_id=approval.approval_id,
        step_id=approval.step_id,
    )

    assert result == {"answer": "Revenue report ready."}
    executor.assert_called_once_with({"query": "Revenue"})

    guard.approval_repository.consume_authorized.assert_called_once_with(approval)

    events = event_names(guard)
    assert events.index("safety.tool_approval_consumed") < events.index("safety.tool_authorized")


@pytest.mark.parametrize(
    "missing",
    ["approval_id", "step_id", "repository"],
)
def test_p4_runtime_missing_approval(guard, execution_approval, missing):
    approval = execution_approval
    executor = Mock()

    kwargs = {
        "approval_id": approval.approval_id,
        "step_id": approval.step_id,
    }

    repository = guard.approval_repository

    if missing == "repository":
        guard.approval_repository = None
    else:
        kwargs[missing] = None

    with pytest.raises(ApprovalRequiredError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
            **kwargs,
        )

    executor.assert_not_called()
    repository.consume_authorized.assert_not_called()


@pytest.mark.parametrize(
    "field",
    [
        "approval_id",
        "step_id",
        "actor_id",
        "task_id",
        "tool_name",
        "argument_hash",
    ],
)
def test_p4_runtime_approval_binding(guard, execution_approval, field):
    from dataclasses import replace

    approval = execution_approval
    executor = Mock()

    replacement = (
        "different_tool"
        if field == "tool_name"
        else "0" * 64
        if field == "argument_hash"
        else uuid4()
    )

    expected = replace(approval, **{field: replacement})

    guard.approval_repository.consume_authorized.side_effect = lambda binding: binding == expected

    with pytest.raises(RuntimeSafetyError, match="invalid or already consumed"):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
            approval_id=approval.approval_id,
            step_id=approval.step_id,
        )

    executor.assert_not_called()


def test_p4_runtime_changed_arguments(guard, execution_approval):
    approval = execution_approval
    call = make_call(guard)
    call.arguments["query"] = "Different revenue report"
    executor = Mock()

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            call,
            executor=executor,
            authorize_resources=lambda call: True,
            approval_id=approval.approval_id,
            step_id=approval.step_id,
        )

    executor.assert_not_called()


def test_p4_runtime_approval_replay(guard, execution_approval):
    approval = execution_approval
    executor = Mock(return_value={"answer": "Report ready."})

    kwargs = {
        "executor": executor,
        "authorize_resources": lambda call: True,
        "approval_id": approval.approval_id,
        "step_id": approval.step_id,
    }

    guard.execute_tool(make_call(guard), **kwargs)

    with pytest.raises(RuntimeSafetyError, match="already consumed"):
        guard.execute_tool(make_call(guard), **kwargs)

    executor.assert_called_once()


def test_p4_runtime_repository_failure(guard, execution_approval):
    approval = execution_approval
    executor = Mock()

    guard.approval_repository.consume_authorized.side_effect = RuntimeError(
        "Internal database failure"
    )

    with pytest.raises(
        RuntimeSafetyError,
        match="Approval verification failed",
    ) as error:
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
            approval_id=approval.approval_id,
            step_id=approval.step_id,
        )

    assert "Internal database failure" not in str(error.value)
    executor.assert_not_called()


@pytest.mark.parametrize("response", [False, None, 1, "true"])
def test_p4_runtime_invalid_repository_response(guard, execution_approval, response):
    approval = execution_approval
    executor = Mock()

    guard.approval_repository.consume_authorized.side_effect = None
    guard.approval_repository.consume_authorized.return_value = response

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
            approval_id=approval.approval_id,
            step_id=approval.step_id,
        )

    executor.assert_not_called()


def test_p4_runtime_resource_denial_before_consumption(guard, execution_approval):
    approval = execution_approval
    executor = Mock()

    with pytest.raises(RuntimeSafetyError, match="Resource access denied"):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: False,
            approval_id=approval.approval_id,
            step_id=approval.step_id,
        )

    guard.approval_repository.consume_authorized.assert_not_called()
    executor.assert_not_called()


def test_p4_runtime_denied_policy_cannot_use_approval(guard, execution_approval):
    approval = execution_approval
    executor = Mock()

    set_policy(guard, PolicyOutcome.DENY)

    with pytest.raises(RuntimeSafetyError, match="Tool execution denied"):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
            approval_id=approval.approval_id,
            step_id=approval.step_id,
        )

    guard.approval_repository.consume_authorized.assert_not_called()
    executor.assert_not_called()


def test_p4_runtime_consumption_audit_failure(guard, execution_approval):
    approval = execution_approval
    executor = Mock()

    def persist(event):
        if event.event_type == "safety.tool_approval_consumed":
            raise RuntimeError("Audit unavailable")

    guard.audit_repository.add.side_effect = persist

    with pytest.raises(RuntimeError, match="Audit unavailable"):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
            approval_id=approval.approval_id,
            step_id=approval.step_id,
        )

    executor.assert_not_called()


def test_p4_registry_approval_cannot_be_bypassed(guard):
    set_policy(guard, PolicyOutcome.ALLOW)
    executor = Mock()

    with pytest.raises(ApprovalRequiredError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
            requires_approval=True,
        )

    executor.assert_not_called()


def test_p4_registry_approval_accepts_valid_binding(guard, execution_approval):
    set_policy(guard, PolicyOutcome.ALLOW)
    approval = execution_approval
    executor = Mock(return_value={"answer": "Report ready."})

    guard.execute_tool(
        make_call(guard),
        executor=executor,
        authorize_resources=lambda call: True,
        requires_approval=True,
        approval_id=approval.approval_id,
        step_id=approval.step_id,
    )

    executor.assert_called_once()


@pytest.mark.parametrize("value", [None, 0, 1, "true", "false"])
def test_p4_invalid_approval_requirement_is_denied(guard, value):
    set_policy(guard, PolicyOutcome.ALLOW)
    executor = Mock()

    with pytest.raises(RuntimeSafetyError):
        guard.execute_tool(
            make_call(guard),
            executor=executor,
            authorize_resources=lambda call: True,
            requires_approval=value,
        )

    executor.assert_not_called()


@pytest.mark.parametrize(
    "tool_name",
    [
        "read_data",
        "generate_report",
        "document_validator",
        "document_extractor",
        "csv_analyzer",
        "result_validator",
        "report_generator",
    ],
)
def test_p4_trusted_registered_tools(guard, tool_name):
    call = make_call(guard).model_copy(update={"tool_name": tool_name})

    decision = guard.policy.check(call)

    assert decision.outcome is PolicyOutcome.ALLOW


@pytest.mark.parametrize(
    "workflow",
    [
        "document_qa",
        "document_summarization",
        "csv_analysis",
        "report_generation",
    ],
)
def test_p4_trusted_workflow_permissions(guard, workflow):
    call = make_call(guard).model_copy(update={"tool_name": "task_processor"})

    decision = guard.policy.check(call, workflow=workflow)

    assert decision.outcome is PolicyOutcome.ALLOW


@pytest.mark.parametrize(
    "workflow",
    [None, "", "unknown", "general_task"],
)
def test_p4_untrusted_workflows_are_denied(guard, workflow):
    call = make_call(guard).model_copy(update={"tool_name": "task_processor"})

    decision = guard.policy.check(call, workflow=workflow)

    assert decision.outcome is PolicyOutcome.DENY


def test_p4_arguments_cannot_select_trusted_workflow(guard):
    call = make_call(guard).model_copy(
        update={
            "tool_name": "task_processor",
            "arguments": {"workflow": "document_qa"},
        }
    )

    assert guard.policy.check(call).outcome is PolicyOutcome.DENY


def test_p4_mutable_legacy_registry_cannot_grant_permission(guard, monkeypatch):
    from app.safety.permission_checker import Permission
    from app.safety.policy_engine import TOOL_PERMISSIONS

    monkeypatch.setitem(
        TOOL_PERMISSIONS,
        "unregistered_tool",
        Permission.READ_DATA,
    )

    call = make_call(guard).model_copy(update={"tool_name": "unregistered_tool"})

    assert guard.policy.check(call).outcome is PolicyOutcome.DENY
