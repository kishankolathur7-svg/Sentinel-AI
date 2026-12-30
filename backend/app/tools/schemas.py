"""Pydantic input/output schemas and canonical hashing for Sentinel-AI agent tools."""

import hashlib
import json
from typing import Any
from uuid import UUID

from pydantic import Field

from app.schemas.common import Contract


def compute_input_hash(tool_name: str, arguments: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash tying a decision to one exact tool call.

    Matches the ``input_hash`` column on ``app.task_steps`` and ``app.approvals``.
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


class CsvAnalysisOutput(Contract):
    document_id: str
    row_count: int = Field(ge=0)
    column_count: int = Field(ge=0)
    columns: list[str]
    missing_cells: int = Field(ge=0)
    numeric_summary: dict[str, dict[str, float]]
    sample_rows: list[dict[str, str]]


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
