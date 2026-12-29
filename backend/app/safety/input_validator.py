
from .config import safety_config
from .schemas import SafetyResult, RiskLevel


def validate_input(user_input: object) -> SafetyResult:

    if not isinstance(user_input, str):
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.MEDIUM,
            reason="Input must be a string",
            violations=["invalid_input_type"]
        )

    if not user_input.strip():
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.MEDIUM,
            reason="Input cannot be empty",
            violations=["empty_input"]
        )

    if len(user_input) > safety_config.max_input_length:
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.MEDIUM,
            reason="Input exceeds maximum length",
            violations=["input_too_long"]
        )

    if "\x00" in user_input:
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.MEDIUM,
            reason="Input contains null characters",
            violations=["invalid_characters"]
        )

    return SafetyResult(
        allowed=True,
        risk_level=RiskLevel.LOW,
        reason="Basic input validation passed"
    )
