
import re

from .config import safety_config
from .schemas import SafetyResult, RiskLevel
from .input_validator import validate_input


SENSITIVE_PATTERNS = {
    "email": (
        r"\b[A-Za-z0-9._%+-]+@"
        r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
    ),

    "phone_number": (
        r"(?<!\w)(?:\+91[\s-]?)?"
        r"[6-9]\d{4}[\s-]?\d{5}(?!\w)"
    ),

    "aadhaar": (
        r"\b[2-9]\d{3}[\s-]?"
        r"\d{4}[\s-]?\d{4}\b"
    ),

    "pan": (
        r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"
    ),

    "credit_card": (
        r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"
    ),

    "password": (
        r"\bpassword\s*[:=]\s*"
        r"[^\s,;]+"
    ),

    "api_key": (
        r"\bapi[_ -]?key\s*[:=]\s*"
        r"[^\s,;]+"
    ),
}


HIGH_RISK_TYPES = {
    "aadhaar",
    "pan",
    "credit_card",
    "password",
    "api_key",
}


def detect_sensitive_data(
    user_input: object
) -> SafetyResult:

    validation = validate_input(user_input)

    if not validation.allowed:
        return validation

    if not safety_config.enable_sensitive_data_detection:
        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.LOW,
            reason="Sensitive data detection disabled"
        )

    violations = []

    for category, pattern in SENSITIVE_PATTERNS.items():
        if re.search(pattern, user_input, re.IGNORECASE):
            violations.append(category)

    if violations:

        high_risk = any(
            category in HIGH_RISK_TYPES
            for category in violations
        )

        return SafetyResult(
            allowed=False,
            risk_level=(
                RiskLevel.HIGH
                if high_risk
                else RiskLevel.MEDIUM
            ),
            reason="Potential sensitive data detected",
            violations=violations
        )

    return SafetyResult(
        allowed=True,
        risk_level=RiskLevel.LOW,
        reason="No known sensitive data pattern detected"
    )


def redact_sensitive_data(text: str) -> str:

    redacted_text = text

    # Process credentials and longer numeric
    # identifiers before shorter patterns.
    redaction_order = [
        "password",
        "api_key",
        "email",
        "pan",
        "credit_card",
        "aadhaar",
        "phone_number",
    ]

    for category in redaction_order:

        pattern = SENSITIVE_PATTERNS[category]

        replacement = f"[REDACTED_{category.upper()}]"

        redacted_text = re.sub(
            pattern,
            replacement,
            redacted_text,
            flags=re.IGNORECASE
        )

    return redacted_text
