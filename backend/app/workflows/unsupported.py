"""Safe handling for unsupported intents and general non-document tasks."""

from app.workflows.common import WorkflowContext, WorkflowResult

SUPPORTED_CAPABILITIES = (
    "document question answering",
    "document summarization",
    "CSV data analysis",
    "report generation",
    "general task assistance",
)


def run_unsupported_intent(context: WorkflowContext) -> WorkflowResult:
    """Return a clear, safe response when a request maps to an unsupported intent."""
    summary = (
        "This request cannot be executed because the requested action is not supported. "
        f"Supported capabilities: {', '.join(SUPPORTED_CAPABILITIES)}."
    )
    return WorkflowResult(
        workflow="unsupported",
        intent="unsupported",
        summary=summary,
        data={
            "supported_capabilities": list(SUPPORTED_CAPABILITIES),
            "rejected": True,
        },
        sources=[],
        is_mock=False,
    )


def run_general_task(context: WorkflowContext) -> WorkflowResult:
    """Handle general non-document requests using an injected LLMGateway or safe fallback."""
    if context.llm is not None:
        llm_response = context.llm.generate(context.task.request)
        text = llm_response.text
        is_mock = llm_response.is_mock
        model = llm_response.model
    else:
        text = (
            f"[mock] Planned task request '{context.task.request}'. "
            "No language model is configured yet."
        )
        is_mock = True
        model = "mock"

    safety = context.safety_pipeline.check_output(text)
    if not safety.allowed:
        raise ValueError(f"Generated output failed safety check: {safety.reason}")

    return WorkflowResult(
        workflow="general_task",
        intent="general_task",
        summary=text,
        data={"model": model},
        sources=[],
        is_mock=is_mock,
    )
