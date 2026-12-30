from math import isfinite

from app.core.interfaces import RetrievedChunk
from app.safety.prompt_injection import detect_prompt_injection
from app.safety.schemas import RiskLevel, SafetyResult
from app.safety.sensitive_data import detect_sensitive_data


class ContextValidator:
    """Validate retrieved document context before LLM generation."""

    def validate_chunk(self, chunk: RetrievedChunk) -> SafetyResult:
        if not isinstance(chunk, RetrievedChunk):
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.HIGH,
                reason="Invalid retrieved chunk",
                violations=["invalid_context_chunk"],
            )

        if not isinstance(chunk.text, str) or not chunk.text.strip():
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.MEDIUM,
                reason="Retrieved context is empty",
                violations=["empty_context"],
            )

        if not isfinite(chunk.score) or not 0 < chunk.score <= 1.000000001:
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.MEDIUM,
                reason="Invalid context similarity score",
                violations=["invalid_context_score"],
            )

        injection_result = detect_prompt_injection(chunk.text)

        if not injection_result.allowed:
            return injection_result

        sensitive_result = detect_sensitive_data(chunk.text)

        if not sensitive_result.allowed:
            return sensitive_result

        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.LOW,
            reason="Retrieved context passed safety validation",
        )

    def validate_context(
        self,
        chunks: list[RetrievedChunk],
    ) -> SafetyResult:
        if not isinstance(chunks, list):
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.HIGH,
                reason="Invalid retrieved context structure",
                violations=["invalid_context_structure"],
            )

        if not chunks:
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.MEDIUM,
                reason="No retrieved context available",
                violations=["missing_context"],
            )

        for chunk in chunks:
            result = self.validate_chunk(chunk)

            if not result.allowed:
                return result

        combined_context = "\n\n".join(chunk.text for chunk in chunks)

        injection_result = detect_prompt_injection(combined_context)

        if not injection_result.allowed:
            return injection_result

        sensitive_result = detect_sensitive_data(combined_context)

        if not sensitive_result.allowed:
            return sensitive_result

        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.LOW,
            reason="All retrieved context passed safety validation",
        )


context_validator = ContextValidator()
