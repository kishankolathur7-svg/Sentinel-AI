import pytest

from app.agents.state import AgentState, TaskStatus


def test_task_creation():
    state = AgentState(task_id="TASK-001", task_description="Analyze a document")

    assert state.status == TaskStatus.PENDING


def test_task_execution():
    state = AgentState(task_id="TASK-001", task_description="Analyze a document")
    state.update_status(TaskStatus.RUNNING)
    state.start_step("Document received")
    state.complete_step("Document received")
    state.complete_step("Document analyzed")

    assert state.status == TaskStatus.RUNNING
    assert len(state.completed_steps) == 2


def test_task_completion():
    state = AgentState(task_id="TASK-001", task_description="Analyze a document")
    state.update_status(TaskStatus.RUNNING)
    state.set_result("Document analysis successful")
    state.update_status(TaskStatus.COMPLETED)

    assert state.status == TaskStatus.COMPLETED
    assert state.result == "Document analysis successful"


def test_failure_handling():
    failed_state = AgentState(
        task_id="TASK-002",
        task_description="Analyze corrupted document",
    )
    failed_state.update_status(TaskStatus.RUNNING)
    failed_state.set_error("Document format is invalid")

    assert failed_state.status == TaskStatus.FAILED
    assert failed_state.error == "Document format is invalid"


def test_retry_handling():
    failed_state = AgentState(
        task_id="TASK-002",
        task_description="Analyze corrupted document",
    )
    failed_state.update_status(TaskStatus.RUNNING)
    failed_state.set_error("Document format is invalid")

    failed_state.retry()

    assert failed_state.retry_count == 1
    assert failed_state.status == TaskStatus.PENDING
    assert failed_state.error is None


def test_invalid_transition():
    state = AgentState(task_id="TASK-001", task_description="Analyze a document")
    state.update_status(TaskStatus.RUNNING)
    state.update_status(TaskStatus.COMPLETED)

    with pytest.raises(ValueError, match="Invalid transition"):
        state.update_status(TaskStatus.RUNNING)
