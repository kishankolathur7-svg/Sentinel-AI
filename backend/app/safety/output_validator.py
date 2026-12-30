from .config import safety_config
from .schemas import RiskLevel, SafetyResult
from .sensitive_data import sensitive_categories


def validate_output(output: object) -> SafetyResult:

    # Check output data type
    if not isinstance(output, str):
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.MEDIUM,
            reason="Output must be a string",
            violations=["invalid_output_type"],
        )

    # Check for empty output
    if not output.strip():
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.MEDIUM,
            reason="Output cannot be empty",
            violations=["empty_output"],
        )

    # Check maximum output length
    if len(output) > safety_config.max_output_length:
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.MEDIUM,
            reason="Output exceeds maximum allowed length",
            violations=["output_too_long"],
        )

    # Check for invalid characters
    if "\x00" in output:
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.MEDIUM,
            reason="Output contains invalid characters",
            violations=["invalid_output_characters"],
        )

    # Detect sensitive data leakage
    if safety_config.enable_sensitive_data_detection:
        violations = [f"output_sensitive_{category}" for category in sensitive_categories(output)]

        if violations:
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.HIGH,
                reason="Potential sensitive data leakage in output",
                violations=violations,
            )

    # Output passed all validation checks
    return SafetyResult(allowed=True, risk_level=RiskLevel.LOW, reason="Output validation passed")
