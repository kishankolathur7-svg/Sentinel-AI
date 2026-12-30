# Sentinel AI - Person 4 Runtime Integration

## Phase 7.4 - Audit integration

RuntimeGuard uses the shared AuditRepository interface and
new_audit_event helper.

Events include trusted actor, task, document and trace identifiers.

Raw prompts, tool arguments, outputs and provider exception
messages are not included in runtime audit details.

Persistence depends on the repository supplied by P1/P3.
Audit hash chaining remains the responsibility of P3.

## Phase 7.5 - Agent policy

Construct RuntimeGuard using an authenticated CurrentUser,
a server-loaded Task and the configured AuditRepository.

Before tool execution, RuntimeGuard checks:

- Task ownership and running status.
- Input safety.
- Registered tool permissions.
- Structured arguments.
- Resource authorization.
- Tool output safety.

P5 must resolve executors from a trusted server-side registry.
Never select an executor directly from model-generated code.

Resource authorization must query trusted ownership records.
Do not use an always-allow callback in production.

Approval-required and unregistered tools are denied.

## Phase 7.6 - Runtime evaluation

Call validate_final_output before saving successful task results.

The worker must not mark a task SUCCEEDED when validation fails.

The worker is responsible for persisting FAILED status,
handling cancellation and checking current task state.

The guard does not update task records itself.

## Phase 7.7 - Testing

The integration suite covers mocked execution, ownership,
policy denial, audit metadata, resource authorization,
provider failure and final output rejection.

Run:

    python -m pytest tests/integration/test_p4_runtime_guard.py -v
    python -m pytest -q
    python -m ruff check .
    python -m ruff format --check .

Real database and provider tests require configured services.

## Phase 7.8 - Team integration checklist

- P1: Connect authenticated users and application repositories.
- P2: Adopt the protected RAG execution path.
- P3: Supply persistent repositories and audit integrity.
- P5: Invoke RuntimeGuard inside the actual worker.
- P5: Enforce current task state and cancellation.
- P5: Register trusted executors and resource authorization.
- All: Verify real providers and database persistence.
- All: Review skipped tests and run CI before merging.

## Known limitations

This is an integration component, not a complete worker.

Task state is a snapshot and must be refreshed by the worker.
The audit repository determines persistence and durability.
Tool execution and audit writes are not atomic.
Final output validation does not prove factual correctness.
Existing unprotected RAG paths remain available.
Live service testing is not covered by mocked tests.
