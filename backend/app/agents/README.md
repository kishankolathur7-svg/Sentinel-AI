# agents

**Owner:** P5

**What goes here:** Task planning, checkpointable execution state, structured audit logging, and the guarded `AgentRunner` implementation.

## Modules

- `state.py`: `AgentState` and `TaskStatus` with explicit mapping (`to_shared_status` / `from_shared_status`) to `app.schemas.task.TaskStatus`, step-limit protection, duplicate-call hash tracking, approval pause/resume, cancellation, and JSON checkpointing (`to_checkpoint` / `from_checkpoint`).
- `planner.py`: `TaskPlanner` — validates `Task` / `Document` compatibility (including ownership and `document_id` match), detects document requirements without substring false positives, and emits JSON-serializable ordered plans with `depends_on` and `ToolCall`-compatible step dictionaries.
- `audit.py`: `AgentAuditLogger` — emits redacted `app.schemas.audit.AuditEvent` records preserving `task_id`, `document_id`, and `trace_id`.
- `protocols.py`: P5-local `CheckpointStore` and `CancelChecker` protocols complementing `app.core.interfaces`.
- `executor.py`: `SentinelAgentRunner` — implements `app.core.interfaces.AgentRunner` with fail-safe default `MockPolicyEngine` (DENY), P4 `SafetyPipeline` input/output checks, P3 `IntentClassifier` + workflow selection, `TaskPlanner`, `ToolRegistry` execution, `PolicyEngine.check()` before every tool, `NEEDS_APPROVAL` pause/resume (with `input_hash` verification), cancellation, deadlines, retry/fallback, evaluation gating, and audit logging.
