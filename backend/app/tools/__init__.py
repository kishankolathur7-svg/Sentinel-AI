"""Sentinel-AI agent tool registry, validation schemas, and built-in safe tools."""

from app.tools.builtins import analyze_csv_content, build_default_registry, extract_document_text
from app.tools.registry import (
    ApprovalRequiredError,
    DuplicateToolCallError,
    InvalidToolArgumentsError,
    InvalidToolOutputError,
    ToolExecutionRecord,
    ToolPolicyDeniedError,
    ToolRegistry,
    ToolSpec,
    UnknownToolError,
)
from app.tools.schemas import compute_argument_hash, compute_input_hash

__all__ = [
    "ApprovalRequiredError",
    "DuplicateToolCallError",
    "InvalidToolArgumentsError",
    "InvalidToolOutputError",
    "ToolExecutionRecord",
    "ToolPolicyDeniedError",
    "ToolRegistry",
    "ToolSpec",
    "UnknownToolError",
    "analyze_csv_content",
    "build_default_registry",
    "compute_argument_hash",
    "compute_input_hash",
    "extract_document_text",
]
