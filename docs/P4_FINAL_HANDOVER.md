
# Sentinel AI - Person 4 AI Engineering Handover

## Scope

Person 4 owns AI safety, reliability, evaluation, execution
security and safety audit integration.

## Part 1 - Safety and reliability

- Input and output validation.
- Prompt injection screening.
- Sensitive data detection and redaction.
- Aadhaar and card checksum validation.
- UUID, date and numeric false-positive handling.
- Protected PDF, CSV and TXT ingestion.
- RAG context validation.
- Provider reliability and typed error handling.
- Retry, timeout and fallback components.

Local implementation commit: 54907a0.

Privacy heuristics require further production review.
Checksums do not prove identity or ownership.

## Part 2 - Agent execution security

- Trusted tool permission resolution.
- Workflow-specific permissions.
- Approval identity and argument binding.
- Canonical argument hashing.
- Approval consumption protocol.
- PostgreSQL atomic consumption implementation.
- Proposed approval migration.
- Fail-closed approval gate.
- Replay protection unit tests.

Local implementation commit: 44ad5b9.

The approval foundation is not yet connected to the live worker.
The migration has not been applied or verified against PostgreSQL.

## Part 3 - Semantic grounding

- Authorization-aware semantic evaluation boundary.
- Claim and quotation verification.
- Independent answer completeness contract.
- Deterministic arithmetic verification.
- Evidence isolation.
- Verification budgets.
- Unsafe answer rejection.
- Safe handling of verifier errors.

The protected semantic evaluator requires trusted verifiers.
Test doubles are not production semantic verifiers.
Existing RAG retains strict verbatim grounding.

## Integration requirements

### Person 1 - Full Stack

- Reconcile approval storage and migration ownership.
- Implement authorized approval creation and decisions.
- Verify approver roles and resource ownership.
- Connect live task state and cancellation.
- Apply migrations in a controlled test environment.
- Verify PostgreSQL concurrency and restart behaviour.
- Connect approval and safety events to the dashboard.

### Person 2 - Generative AI

- Provide production claim and completeness verifiers.
- Provide trusted structured claim extraction.
- Bind calculation operands to the intended source facts.
- Integrate protected semantic evaluation into RAG.
- Preserve strict grounding when semantic verification
  is unavailable.
- Verify semantic answers against real documents.

### Person 3 - Data Engineering

- Verify audit hash-chain integrity.
- Verify persistent audit storage and event ordering.
- Verify trace, actor, task and document identifiers.
- Confirm sensitive content is excluded from audit events.

### Person 5 - AI Agents

- Route every production tool execution through RuntimeGuard.
- Resolve permissions using trusted workflow metadata.
- Supply server-side resource authorization.
- Pass approval IDs to persistent approval consumption.
- Recheck live task state before execution.
- Prevent cancellation, resume and checkpoint bypasses.
- Validate final output before persistence.

## Release acceptance criteria

- Complete backend regression tests pass.
- Ruff lint and formatting pass.
- PostgreSQL integration tests pass.
- Approval consumption succeeds exactly once under concurrency.
- Unauthorized and cancelled tasks cannot execute tools.
- Missing runtime safety components fail closed.
- Real semantic verifiers reject unsupported claims.
- Website integration is verified.
- Audit records remain private and tamper-evident.

## Release status

Local implementation is not equivalent to production readiness.

Skipped tests, unapplied migrations and outstanding teammate
integration must be resolved before production deployment.
