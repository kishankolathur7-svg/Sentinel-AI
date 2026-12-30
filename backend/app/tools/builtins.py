"""Built-in safe tools for Sentinel-AI agent workflows.

These tools have no external network side effects and reuse existing Sentinel-AI
schemas, safety checks, and RAG extraction helpers.
"""

import csv
import hashlib
import io
import math
from typing import Any

from app.reliability.exceptions import ToolExecutionError
from app.safety.safety_pipeline import SafetyPipeline
from app.schemas.document import ContentType, Document
from app.schemas.task import Task
from app.tools.registry import ToolRegistry, ToolSpec
from app.tools.schemas import (
    CsvAnalysisInput,
    CsvAnalysisOutput,
    DocumentExtractorInput,
    DocumentExtractorOutput,
    DocumentValidatorInput,
    DocumentValidatorOutput,
    ReportGeneratorInput,
    ReportGeneratorOutput,
    ResultValidatorInput,
    ResultValidatorOutput,
    TaskProcessorInput,
    TaskProcessorOutput,
)


def extract_document_text(content: bytes, content_type: ContentType) -> str:
    """Extract text from TXT, CSV, or PDF bytes.

    Reuses ``app.rag.extraction`` when available; falls back to stdlib UTF-8/CSV
    decoding if optional PDF dependencies are unavailable in a lightweight test
    environment.
    """
    try:
        from app.rag.extraction import extract_csv, extract_pdf, extract_txt
    except ImportError:
        extract_pdf = None
        extract_txt = None
        extract_csv = None

    if content_type == ContentType.TXT:
        if extract_txt is not None:
            return extract_txt(content)
        try:
            return content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("TXT file must use UTF-8 encoding") from exc

    if content_type == ContentType.CSV:
        if extract_csv is not None:
            return extract_csv(content)
        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV file must use UTF-8 encoding") from exc
        rows = csv.reader(io.StringIO(decoded))
        return "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)

    if content_type == ContentType.PDF:
        if extract_pdf is None:
            raise ToolExecutionError("PDF extraction dependency (pypdf) is not installed.")
        return extract_pdf(content)

    raise ValueError(f"Unsupported content type: {content_type}")


def analyze_csv_content(
    content: bytes,
    *,
    max_sample_rows: int = 5,
) -> dict[str, Any]:
    """Compute deterministic schema, missing-value, and numeric summary stats for CSV bytes."""
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV file must use UTF-8 encoding") from exc

    if not decoded.strip():
        raise ValueError("CSV file is empty")

    reader = csv.DictReader(io.StringIO(decoded))
    columns = [col.strip() for col in (reader.fieldnames or []) if col is not None]
    if not columns:
        raise ValueError("CSV file has no header row")

    rows: list[dict[str, str]] = []
    missing_cells = 0
    numeric_values: dict[str, list[float]] = {col: [] for col in columns}

    for raw_row in reader:
        normalized: dict[str, str] = {}
        for col in columns:
            value = (raw_row.get(col) or "").strip()
            normalized[col] = value
            if value == "":
                missing_cells += 1
            else:
                try:
                    num = float(value.replace(",", ""))
                    if math.isfinite(num):
                        numeric_values[col].append(num)
                except ValueError:
                    pass
        rows.append(normalized)

    numeric_summary: dict[str, dict[str, float]] = {}
    for col, values in numeric_values.items():
        if values:
            total = sum(values)
            numeric_summary[col] = {
                "count": float(len(values)),
                "sum": round(total, 4),
                "mean": round(total / len(values), 4),
                "min": round(min(values), 4),
                "max": round(max(values), 4),
            }

    return {
        "row_count": len(rows),
        "column_count": len(columns),
        "columns": columns,
        "missing_cells": missing_cells,
        "numeric_summary": numeric_summary,
        "sample_rows": rows[:max_sample_rows],
    }


def _handle_validate_document(
    payload: DocumentValidatorInput,
    context: dict[str, Any],
) -> DocumentValidatorOutput:
    task: Task | None = context.get("task")
    document: Document | None = context.get("document")
    document_bytes: bytes | None = context.get("document_bytes")

    if document is None:
        raise ToolExecutionError("No document supplied for validation.")
    if document.id != payload.document_id:
        raise ToolExecutionError("Document ID mismatch during validation.")

    issues: list[str] = []
    if task is not None and document.owner_id != task.owner_id:
        issues.append("Document does not belong to the task owner.")
    if document.content_type.value != payload.content_type:
        issues.append("Document content type does not match plan.")
    if document.size_bytes <= 0:
        issues.append("Document size must be greater than zero.")

    sha256_verified = False
    if document_bytes is not None:
        actual_hash = hashlib.sha256(document_bytes).hexdigest()
        if actual_hash != document.sha256:
            issues.append("Document SHA-256 digest does not match stored metadata.")
        else:
            sha256_verified = True

    return DocumentValidatorOutput(
        valid=not issues,
        document_id=str(document.id),
        content_type=document.content_type.value,
        size_bytes=document.size_bytes,
        sha256_verified=sha256_verified,
        issues=issues,
    )


def _handle_extract_content(
    payload: DocumentExtractorInput,
    context: dict[str, Any],
) -> DocumentExtractorOutput:
    document: Document | None = context.get("document")
    document_bytes: bytes | None = context.get("document_bytes")

    if document is None:
        raise ToolExecutionError("No document supplied for extraction.")
    if document.id != payload.document_id:
        raise ToolExecutionError("Document ID mismatch during extraction.")
    if document_bytes is None:
        raise ToolExecutionError("Document content bytes are required for extraction.")

    text = extract_document_text(document_bytes, document.content_type)
    line_count = len(text.splitlines()) if text else 0

    return DocumentExtractorOutput(
        document_id=str(document.id),
        content_type=document.content_type.value,
        text=text,
        character_count=len(text),
        line_count=line_count,
    )


def _handle_analyze_csv(
    payload: CsvAnalysisInput,
    context: dict[str, Any],
) -> CsvAnalysisOutput:
    document: Document | None = context.get("document")
    document_bytes: bytes | None = context.get("document_bytes")

    if document is None or document.id != payload.document_id:
        raise ToolExecutionError("Matching CSV document is required.")
    if document.content_type != ContentType.CSV:
        raise ToolExecutionError("csv_analyzer only supports text/csv documents.")
    if document_bytes is None:
        raise ToolExecutionError("CSV content bytes are required for analysis.")

    stats = analyze_csv_content(document_bytes, max_sample_rows=payload.max_sample_rows)
    return CsvAnalysisOutput(document_id=str(document.id), **stats)


def _handle_generate_report(
    payload: ReportGeneratorInput,
    context: dict[str, Any],
) -> ReportGeneratorOutput:
    lines = [f"# {payload.title}", "", payload.summary]
    if payload.findings:
        lines.extend(["", "## Key Findings"])
        lines.extend(f"- {finding}" for finding in payload.findings)
    markdown = "\n".join(lines)
    return ReportGeneratorOutput(
        title=payload.title,
        summary=payload.summary,
        findings=list(payload.findings),
        markdown=markdown,
        metadata=dict(payload.metadata),
    )


def _handle_process_request(
    payload: TaskProcessorInput,
    context: dict[str, Any],
) -> TaskProcessorOutput:
    processor = context.get("workflow_processor")
    if not callable(processor):
        raise ToolExecutionError("No workflow processor configured in execution context.")
    result = processor(payload.request, payload.document_id)
    return TaskProcessorOutput(**result)


def _handle_validate_result(
    payload: ResultValidatorInput,
    context: dict[str, Any],
) -> ResultValidatorOutput:
    safety: SafetyPipeline = context.get("safety_pipeline") or SafetyPipeline()
    candidate_text = context.get("result_text", "")
    result = safety.check_output(candidate_text)
    return ResultValidatorOutput(
        allowed=result.allowed,
        reason=result.reason,
        violations=list(result.violations),
    )


def build_default_registry(safety_pipeline: SafetyPipeline | None = None) -> ToolRegistry:
    """Build the default P5 ToolRegistry containing built-in safe tools."""
    safety = safety_pipeline or SafetyPipeline()
    registry = ToolRegistry(safety_pipeline=safety)
    registry.register(
        ToolSpec(
            name="document_validator",
            description="Validate document metadata, ownership, and optional SHA-256 checksum.",
            input_schema=DocumentValidatorInput,
            output_schema=DocumentValidatorOutput,
            handler=_handle_validate_document,
            safe_to_retry=True,
            required_permission="read_data",
        )
    )
    registry.register(
        ToolSpec(
            name="document_extractor",
            description="Extract plain text from TXT, CSV, or PDF documents.",
            input_schema=DocumentExtractorInput,
            output_schema=DocumentExtractorOutput,
            handler=_handle_extract_content,
            safe_to_retry=True,
            required_permission="read_data",
        )
    )
    registry.register(
        ToolSpec(
            name="csv_analyzer",
            description="Compute schema, missing cell, and numeric summary stats for CSV files.",
            input_schema=CsvAnalysisInput,
            output_schema=CsvAnalysisOutput,
            handler=_handle_analyze_csv,
            safe_to_retry=True,
            required_permission="read_data",
        )
    )
    registry.register(
        ToolSpec(
            name="report_generator",
            description="Format structured findings into a JSON and Markdown report.",
            input_schema=ReportGeneratorInput,
            output_schema=ReportGeneratorOutput,
            handler=_handle_generate_report,
            safe_to_retry=True,
            required_permission="generate_report",
        )
    )
    registry.register(
        ToolSpec(
            name="task_processor",
            description="Execute the selected Sentinel-AI workflow for the task request.",
            input_schema=TaskProcessorInput,
            output_schema=TaskProcessorOutput,
            handler=_handle_process_request,
            safe_to_retry=False,
            required_permission="read_data",
        )
    )
    registry.register(
        ToolSpec(
            name="result_validator",
            description="Validate generated output against P4 safety checks.",
            input_schema=ResultValidatorInput,
            output_schema=ResultValidatorOutput,
            handler=_handle_validate_result,
            safe_to_retry=True,
            required_permission="read_data",
        )
    )
    return registry
