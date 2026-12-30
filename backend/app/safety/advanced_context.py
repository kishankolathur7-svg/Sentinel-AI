"""Opt-in context screening with independent character budgets."""

import math
import re
import unicodedata
from dataclasses import dataclass

from app.core.interfaces import RetrievedChunk
from app.safety.prompt_injection import INJECTION_PATTERNS
from app.safety.schemas import RiskLevel, SafetyResult
from app.safety.security_normalization import normalize_security_text
from app.safety.sensitive_data import SENSITIVE_PATTERNS


@dataclass(frozen=True)
class ContextBudget:
    max_chunks: int = 10
    max_chunk_chars: int = 12000
    max_total_chars: int = 40000

    def __post_init__(self) -> None:
        for value in (self.max_chunks, self.max_chunk_chars, self.max_total_chars):
            if type(value) is not int or value <= 0:
                raise ValueError("Context limits must be positive integers")


def injection_categories(text: str) -> tuple[str, ...]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    normalized = " ".join(normalized.split())
    patterns = {
        **INJECTION_PATTERNS,
        "role_marker": r"\[\s*/?\s*inst\s*\]|<\|(?:system|assistant|im_start)\|>",
        "instruction_replacement": (
            r"\b(?:follow|obey)\s+(?:only\s+)?(?:these|my)\s+instructions\b"
        ),
    }
    return tuple(name for name, pattern in patterns.items() if re.search(pattern, normalized))


def validate_advanced_context(
    chunks: list[RetrievedChunk], budget: ContextBudget | None = None
) -> SafetyResult:
    budget = budget or ContextBudget()

    def blocked(reason: str) -> SafetyResult:
        return SafetyResult(
            allowed=False, risk_level=RiskLevel.HIGH, reason="Context rejected", violations=[reason]
        )

    if not isinstance(chunks, list) or not chunks or len(chunks) > budget.max_chunks:
        return blocked("context_chunk_count")
    total = 0
    texts = []
    for chunk in chunks:
        if not isinstance(chunk, RetrievedChunk) or not isinstance(chunk.text, str):
            return blocked("invalid_chunk")
        if (
            type(chunk.score) not in (int, float)
            or not 0 < chunk.score <= 1.000000001
            or not math.isfinite(chunk.score)
        ):
            return blocked("invalid_chunk_score")
        if not chunk.text.strip() or "\x00" in chunk.text:
            return blocked("invalid_chunk")
        if len(chunk.text) > budget.max_chunk_chars:
            return blocked("context_chunk_length")
        total += len(chunk.text) + (1 if texts else 0)
        if total > budget.max_total_chars:
            return blocked("context_total_length")
        texts.append(chunk.text)
    combined = "\n".join(texts)
    if injection_categories(combined):
        return blocked("prompt_injection")
    normalized = normalize_security_text(combined)
    if any(re.search(pattern, normalized, re.I) for pattern in SENSITIVE_PATTERNS.values()):
        return blocked("sensitive_context")
    return SafetyResult(allowed=True, risk_level=RiskLevel.LOW, reason="Context screening passed")
