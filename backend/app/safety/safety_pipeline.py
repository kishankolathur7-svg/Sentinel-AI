from .input_validator import validate_input
from .output_validator import validate_output
from .permission_checker import check_permission
from .prompt_injection import detect_prompt_injection
from .schemas import RiskLevel, SafetyResult
from .sensitive_data import detect_sensitive_data


class SafetyPipeline:
    """Central entry point for AI safety checks."""

    def check_input(self, user_input: object) -> SafetyResult:
        checks = (
            validate_input,
            detect_prompt_injection,
            detect_sensitive_data,
        )

        for check in checks:
            result = check(user_input)

            if not result.allowed:
                return result

        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.LOW,
            reason="All input safety checks passed",
        )

    def check_action(self, role: object, action: object) -> SafetyResult:
        return check_permission(role, action)

    def check_output(self, output: object) -> SafetyResult:
        return validate_output(output)


safety_pipeline = SafetyPipeline()
