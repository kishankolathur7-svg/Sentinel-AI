# workflows

**Owner:** P5

**What goes here:** Intent-driven workflow selection and task execution workflows started by `SentinelAgentRunner`.

## Modules

- `common.py`: `WorkflowContext` and `WorkflowResult`.
- `selector.py`: `WorkflowSelector` integrating P3's `IntentClassifier` with safe rule-based fallbacks and explicit `unsupported` intent detection.
- `document_qa.py`: Safe RAG Q&A integrating P2's `run_rag_workflow` / `Retriever` (strictly scoped by `owner_id` / `document_id`) and P4's `SafetyPipeline.check_output`.
- `summarization.py`: Document summarization with LLM gateway support or honest extractive fallback (`is_mock=True`).
- `csv_analysis.py`: Calculated answers from P3's `app.data.csv_analysis`. The LLM only helps when the question is not understood.
- `report_generation.py`: Structured JSON + Markdown report generation with output safety validation.
- `unsupported.py`: Safe refusal response for unsupported intents and `run_general_task` fallback.
