"""Structured report generation workflow."""

from app.schemas.document import ContentType
from app.tools.builtins import analyze_csv_content, extract_document_text
from app.workflows.common import WorkflowContext, WorkflowResult


def run_report_generation(context: WorkflowContext) -> WorkflowResult:
    """Generate a safe JSON and Markdown report from task context and optional document."""
    document = context.document
    findings: list[str] = []
    sources: list[dict[str, object]] = []
    metadata: dict[str, object] = {
        "task_id": str(context.task.id),
        "trace_id": context.task.trace_id,
    }
    is_mock = False

    if document is not None:
        if document.owner_id != context.task.owner_id:
            raise ValueError("Document does not belong to the task owner.")
        metadata["document_id"] = str(document.id)
        metadata["content_type"] = document.content_type.value
        sources.append({"document_id": str(document.id), "score": 1.0})

        if document.content_type == ContentType.CSV and context.document_bytes is not None:
            stats = analyze_csv_content(context.document_bytes)
            findings.append(
                f"Dataset contains {stats['row_count']} rows and {stats['column_count']} columns."
            )
            findings.append(f"Detected {stats['missing_cells']} missing cells.")
            if stats["invalid_cells"]:
                findings.append(
                    f"Detected {stats['invalid_cells']} cells with text in a column of numbers."
                )
            if stats["duplicate_rows"]:
                findings.append(f"Detected {stats['duplicate_rows']} repeated rows.")
            for col, summary in stats["numeric_summary"].items():
                values = ", ".join(
                    f"{name}={summary[name]:,}"
                    for name in ("mean", "median", "std", "min", "max", "sum")
                    if summary[name] is not None
                )
                findings.append(f"Column '{col}': {values}.")
        else:
            text = context.extracted_text
            if text is None and context.document_bytes is not None:
                text = extract_document_text(context.document_bytes, document.content_type)
            if text and text.strip():
                word_count = len(text.split())
                findings.append(f"Source document contains {word_count} words.")
                excerpt = " ".join(text.split())[:240]
                findings.append(f"Excerpt: {excerpt}")

    if not findings:
        findings.append(f"Request analyzed: {context.task.request}")

    if context.llm is not None:
        prompt = (
            "Write a brief executive summary based solely on these findings.\n"
            f"Request: {context.task.request}\nFindings:\n" + "\n".join(findings)
        )
        llm_response = context.llm.generate(prompt)
        summary = llm_response.text
        is_mock = llm_response.is_mock
        metadata["model"] = llm_response.model
    else:
        title = f"Sentinel-AI Report: {document.filename}" if document else "Sentinel-AI Report"
        summary = f"{title}. Generated {len(findings)} finding(s) for the requested analysis."
        metadata["model"] = "deterministic-report-generator"

    title = f"Report: {document.filename}" if document else "Sentinel-AI Report"
    markdown_lines = [f"# {title}", "", summary, "", "## Key Findings"]
    markdown_lines.extend(f"- {item}" for item in findings)
    markdown = "\n".join(markdown_lines)

    safety = context.safety_pipeline.check_output(markdown)
    if not safety.allowed:
        raise ValueError(f"Generated report failed safety check: {safety.reason}")

    return WorkflowResult(
        workflow="report_generation",
        intent="report_generation",
        summary=summary,
        data={
            "title": title,
            "findings": findings,
            "markdown": markdown,
            "metadata": metadata,
        },
        sources=sources,
        is_mock=is_mock,
    )
