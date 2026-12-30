# P4 integration handoff

P1: persist allowlisted audit event types and risk/error codes with trusted actor, task and trace IDs. Never persist raw prompts, provider exceptions or secrets. Confirm approval and role contracts.

P2: call document privacy screening before external embedding; use approved processed text only. Route RAG through the safe workflow with authorized document IDs. Apply advanced context screening and model token limits. Confirm answer and abstention contracts.

P3: enforce document ownership in retrieval, provide trusted numerical references and implement audit hash integrity.

P5: enforce policy before tools, validate arguments and resource ownership, evaluate output before success, and propagate deadlines and safe audit events. Retries and fallback require explicit authorization; never send confidential data to unapproved providers.

Limits: regex screening is heuristic; grounding is verbatim; synchronous deadlines cannot interrupt calls. Live provider and database tests, approval workflow, safe audit persistence and runtime wiring remain pending. Run pytest -q -rs to inspect skipped tests.
