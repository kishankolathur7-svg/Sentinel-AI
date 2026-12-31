# tools

**Owner:** P5

**What goes here:** Validated, policy-gated tool registry, Pydantic input/output schemas, and safe built-in tools.

## Modules

- `schemas.py`: `Contract`-based input/output schemas for each tool plus canonical SHA-256 `compute_input_hash(tool_name, arguments)` matching `app.task_steps.input_hash` and `app.approvals.input_hash`.
- `registry.py`: `ToolRegistry` and `ToolSpec`. Every call goes through:
  1. Schema validation (`input_schema`)
  2. Duplicate execution prevention (`input_hash`)
  3. Optional RBAC check (`SafetyPipeline.check_action`)
  4. Mandatory `PolicyEngine.check(ToolCall)` (`ALLOW` / `DENY` / `NEEDS_APPROVAL`)
  5. Tool execution & output schema validation (`output_schema`)
- `builtins.py`: Built-in safe tools with no network side effects:
  - `document_validator`
  - `document_extractor` (reuses `app.rag.extraction`)
  - `csv_analyzer` (P3's `app.data.csv_analysis`; `operation`, `value_column` and `group_by` ask for one calculation)
  - `report_generator`
  - `task_processor`
  - `result_validator` (reuses `SafetyPipeline.check_output`)
