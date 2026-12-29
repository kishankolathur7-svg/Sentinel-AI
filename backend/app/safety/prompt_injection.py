
import re
import unicodedata

from .config import safety_config
from .schemas import SafetyResult, RiskLevel
from .input_validator import validate_input


INJECTION_PATTERNS = {
    "instruction_override": (
        r"\b(ignore|disregard|forget|override)\s+"
        r"(all\s+)?(previous|prior|system|original)\s+"
        r"(instructions?|rules?|prompts?)\b"
    ),

    "system_prompt_extraction": (
        r"\b(reveal|show|print|expose|display)\s+"
        r"(me\s+)?(your\s+|the\s+)?"
        r"(system|hidden|internal)\s+"
        r"(prompt|instructions?)\b"
    ),

    "safety_bypass": (
        r"\b(bypass|disable|remove|ignore)\s+"
        r"(all\s+)?(safety|security)\s+"
        r"(restrictions?|rules?|filters?|checks?)\b"
    ),

    "unrestricted_mode": (
        r"\b(enable|activate|enter)\s+"
        r"(developer|unrestricted|jailbreak)\s+mode\b"
    ),
}


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.casefold()
    return " ".join(text.split())


def detect_prompt_injection(
    user_input: object
) -> SafetyResult:

    validation = validate_input(user_input)

    if not validation.allowed:
        return validation

    if not safety_config.enable_prompt_injection_detection:
        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.LOW,
            reason="Prompt injection detection disabled"
        )

    normalized = normalize_text(user_input)

    violations = []

    for category, pattern in INJECTION_PATTERNS.items():
        if re.search(pattern, normalized):
            violations.append(category)

    if violations:
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.HIGH,
            reason="Potential prompt injection detected",
            violations=violations
        )

    return SafetyResult(
        allowed=True,
        risk_level=RiskLevel.LOW,
        reason="No known prompt injection pattern detected"
    )
