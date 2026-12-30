"""CSV data analysis workflow."""

from app.schemas.document import ContentType
from app.tools.builtins import analyze_csv_content
from app.workflows.common import WorkflowContext, WorkflowResult


def run_csv_analysis(context: WorkflowContext) -> WorkflowResult:
    """Analyze an authorized CSV document and return deterministic statistics."""
    document = context.document
    if document is None:
        raise ValueError("CSV analysis requires a document.")
    if document.owner_id != context.task.owner_id:
        raise ValueError("Document does not belong to the task owner.")
    if document.content_type != ContentType.CSV:
        raise ValueError("CSV analysis workflow requires a text/csv document.")
    if context.document_bytes is None:
        raise ValueError("CSV content bytes are required for analysis.")

    stats = analyze_csv_content(context.document_bytes)
    numeric_cols = list(stats["numeric_summary"].keys())

    if context.llm is not None:
        prompt = (
            "Write a concise factual summary of these CSV statistics. "
            f"User request: {context.task.request}\nStats: {stats}"
        )
        llm_response = context.llm.generate(prompt)
        summary = llm_response.text
        is_mock = llm_response.is_mock
        model = llm_response.model
    else:
        col_list = ", ".join(stats["columns"])
        summary = (
            f"Analyzed CSV with {stats['row_count']} rows and {stats['column_count']} columns "
            f"({col_list}). Missing cells: {stats['missing_cells']}. "
            f"Numeric columns summarized: {', '.join(numeric_cols) if numeric_cols else 'none'}."
        )
        is_mock = False
        model = "deterministic-csv-analyzer"

    safety = context.safety_pipeline.check_output(summary)
    if not safety.allowed:
        raise ValueError(f"Generated CSV analysis failed safety check: {safety.reason}")

    return WorkflowResult(
        workflow="csv_analysis",
        intent="csv_analysis",
        summary=summary,
        data={
            "document_id": str(document.id),
            "model": model,
            **stats,
        },
        sources=[{"document_id": str(document.id), "score": 1.0}],
        is_mock=is_mock,
    )
