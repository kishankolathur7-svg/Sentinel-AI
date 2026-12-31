"""Pydantic input/output schemas and canonical hashing for Sentinel-AI agent tools."""

import hashlib
import json
from typing import Any
from uuid import UUID

from pydantic import Field

from app.data.csv_table import Operation
from app.schemas.common import Contract


def compute_argument_hash(arguments: dict[str, Any]) -> str:
    """Compute P4-compatible SHA-256 hash of canonical tool arguments only.

    Matches ``app.safety.approval_security.canonical_argument_hash(arguments)``.
    ``tool_name`` is validated and bound separately.
    """
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object.")
    payload = json.dumps(
        arguments,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_input_hash(tool_name: str, arguments: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 replay key binding tool_name and arguments.

    Retained for checkpoint replay protection (``executed_call_hashes``) and legacy
    approval verification. New approvals also store ``compute_argument_hash(arguments)``.
    """
    payload = json.dumps(
        {"tool_name": tool_name, "arguments": arguments},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class DocumentValidatorInput(Contract):
    document_id: UUID
    content_type: str = Field(min_length=1, max_length=100)


class DocumentValidatorOutput(Contract):
    valid: bool
    document_id: str
    content_type: str
    size_bytes: int = Field(ge=0)
    sha256_verified: bool
    issues: list[str] = Field(default_factory=list)


class DocumentExtractorInput(Contract):
    document_id: UUID
    content_type: str = Field(min_length=1, max_length=100)


class DocumentExtractorOutput(Contract):
    document_id: str
    content_type: str
    text: str
    character_count: int = Field(ge=0)
    line_count: int = Field(ge=0)


class CsvAnalysisInput(Contract):
    document_id: UUID
    max_sample_rows: int = Field(default=5, ge=1, le=50)
    # One extra calculation. `count` counts rows; all others need `value_column`.
    operation: Operation | None = None
    value_column: str | None = Field(default=None, min_length=1, max_length=200)
    group_by: str | None = Field(default=None, min_length=1, max_length=200)


class CsvAnalysisOutput(Contract):
    document_id: str
    row_count: int = Field(ge=0)
    column_count: int = Field(ge=0)
    columns: list[str]
    missing_cells: int = Field(ge=0)
    # Text in a column of numbers.
    invalid_cells: int = Field(ge=0)
    empty_rows: int = Field(ge=0)
    uneven_rows: int = Field(ge=0)
    duplicate_rows: int = Field(ge=0)
    missing_by_column: dict[str, int]
    # Null when there are too few numbers, or when P4 would take the number for a phone number.
    numeric_summary: dict[str, dict[str, float | None]]
    sample_rows: list[dict[str, str]]
    aggregation: dict[str, Any] | None


class ReportGeneratorInput(Contract):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=10000)
    findings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReportGeneratorOutput(Contract):
    title: str
    summary: str
    findings: list[str]
    markdown: str
    metadata: dict[str, Any]


class TaskProcessorInput(Contract):
    request: str = Field(min_length=1, max_length=4000)
    document_id: UUID | None = None


class TaskProcessorOutput(Contract):
    workflow: str
    intent: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    is_mock: bool


class ResultValidatorInput(Contract):
    pass


class ResultValidatorOutput(Contract):
    allowed: bool
    reason: str
    violations: list[str] = Field(default_factory=list)
