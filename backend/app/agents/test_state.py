
from state import AgentState, TaskStatus


print("\n===== TEST 1: TASK CREATION =====")

state = AgentState(
    task_id="TASK-001",
    task_description="Analyze a document"
)

assert state.status == TaskStatus.PENDING
print("PASS: Task created successfully")


print("\n===== TEST 2: TASK EXECUTION =====")

state.update_status(TaskStatus.RUNNING)
state.start_step("Document received")
state.complete_step("Document received")
state.complete_step("Document analyzed")

assert state.status == TaskStatus.RUNNING
assert len(state.completed_steps) == 2

print("PASS: Task execution works")
print("Completed steps:", state.completed_steps)


print("\n===== TEST 3: TASK COMPLETION =====")

state.set_result("Document analysis successful")
state.update_status(TaskStatus.COMPLETED)

assert state.status == TaskStatus.COMPLETED

print("PASS: Task completed")
print("Result:", state.result)


print("\n===== TEST 4: FAILURE HANDLING =====")

failed_state = AgentState(
    task_id="TASK-002",
    task_description="Analyze corrupted document"
)

failed_state.update_status(TaskStatus.RUNNING)
failed_state.set_error("Document format is invalid")

assert failed_state.status == TaskStatus.FAILED

print("PASS: Failure recorded")
print("Error:", failed_state.error)


print("\n===== TEST 5: RETRY HANDLING =====")

failed_state.retry()

assert failed_state.retry_count == 1
assert failed_state.status == TaskStatus.PENDING
assert failed_state.error is None

print("PASS: Retry successful")
print("Retry count:", failed_state.retry_count)


print("\n===== TEST 6: INVALID TRANSITION =====")

try:
    state.update_status(TaskStatus.RUNNING)
except ValueError:
    print("PASS: Invalid transition rejected")
else:
    raise AssertionError("Invalid transition was accepted")


print("\n===== ALL TESTS COMPLETED =====")
