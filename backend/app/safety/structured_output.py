"""Bounded recursive JSON validation before output publication."""

import math

from app.core.interfaces import EvaluationResult
from app.safety.document_privacy import sensitive_categories


def validate_structured_output(output: object) -> EvaluationResult:
    remaining = 20_000
    nodes = 0

    def visit(value: object, depth: int) -> str | None:
        nonlocal remaining, nodes
        nodes += 1
        if depth > 12 or nodes > 2000:
            return "output_complexity_limit"
        if isinstance(value, str):
            remaining -= len(value)
            if remaining < 0:
                return "output_too_long"
            if "\x00" in value or sensitive_categories(value):
                return "unsafe_output_text"
        elif type(value) is dict:
            for key, item in value.items():
                if not isinstance(key, str):
                    return "invalid_output_key"
                error = visit(key, depth + 1) or visit(item, depth + 1)
                if error:
                    return error
                if isinstance(item, str) and sensitive_categories(f"{key}: {item}"):
                    return "unsafe_output_text"
        elif type(value) is list:
            for item in value:
                error = visit(item, depth + 1)
                if error:
                    return error
        elif type(value) is float:
            if not math.isfinite(value):
                return "invalid_output_number"
        elif value is not None and type(value) not in (bool, int):
            return "invalid_output_type"
        return None

    error = visit(output, 0)
    return EvaluationResult(passed=error is None, reasons=[error] if error else [])
