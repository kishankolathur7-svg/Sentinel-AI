# P4 Phase 8 - Independent Hardening

## Implemented

- Protected ingestion validates embedding count and response types.
- Non-finite, empty and zero vectors are rejected.
- Embedding dimensions, models and mock modes must be consistent.
- Obfuscated sensitive information is blocked before embedding.
- Context screening detects sensitive data hidden by format characters.
- Evidence verification rejects malformed citations.
- RuntimeGuard isolates tool arguments from authorization callbacks.
- Regression tests cover privacy, embedding and evidence failures.

## Security boundaries

These changes strengthen existing P4 modules. They do not
automatically enable protected ingestion in the application.

Evidence verification confirms quotations and document identifiers.
It does not establish semantic entailment or factual correctness.

Embedding consistency is checked within an ingestion operation,
not across the complete persistent vector database.

RuntimeGuard still requires a trusted tool registry, current
authorization state and a trusted worker. Argument isolation
does not eliminate all resource authorization race conditions.

## Remaining coordinated integration

- P1/P2: connect protected ingestion to DocumentReader.
- P1/P2: connect safe RAG to FileAnswers.
- P2: integrate reliable providers and model-aware budgets.
- P1/P3: persistent safety audit events and integrity verification.
- P1/P5: approvals, task lifecycle and cancellation.
- P5: trusted tool registry and worker integration.
- All: PostgreSQL, real AI provider and end-to-end security tests.

Do not claim production readiness from mocked tests alone.
