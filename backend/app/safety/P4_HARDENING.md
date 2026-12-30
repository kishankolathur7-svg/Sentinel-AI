# P4 hardening batch

New opt-in helpers; existing runtime is unchanged.

- P2: call validate_document_privacy on extracted text before chunking or embedding; reject BLOCK and use only processed_text. Never log processed_text.
- P5: call validate_structured_output in addition to the existing output evaluator; reject failures.
- P2/P5: verify_evidence checks quotations against cited retrieved document IDs; it does not establish semantic grounding or correctness.
- P4: dedicated embedding adapter tests cover success, malformed response and timeout.

Provisional limits: one million document characters, 20,000 output text characters, 2,000 nodes, depth 12. Regex screening is incomplete. Existing context limits, provider retry policies, approval, task-specific semantic evaluation and runtime audit integration remain pending.
