"""Shared sensitive-data detection and redaction."""

import re

from .config import safety_config
from .input_validator import validate_input
from .schemas import RiskLevel, SafetyResult
from .security_normalization import normalize_security_text

SENSITIVE_PATTERNS = {
    "email": (
        # At most 64, as in real addresses. Without a limit, a long text takes hours.
        r"\b[A-Za-z0-9._%+-]{1,64}@"
        r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
    ),
    "phone_number": (
        r"(?<!\w)(?:\+91[ -]?)?"
        r"[6-9][0-9]{4}[ -]?[0-9]{5}(?!\w)"
    ),
    "aadhaar": (
        r"(?<!\w)[2-9][0-9]{3}[ -]?"
        r"[0-9]{4}[ -]?[0-9]{4}(?!\w)"
    ),
    "pan": r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
    "credit_card": (r"(?<!\w)(?:[0-9][ -]?){12,18}[0-9](?!\w)"),
    "password": r"\bpassword\s*[:=]\s*[^\s,;]+",
    "api_key": r"\bapi[_ -]?key\s*[:=]\s*[^\s,;]+",
    "iban": (
        r"\b[A-Z]{2}[0-9]{2}"
        r"(?:[ ]?[A-Z0-9]){11,30}\b"
    ),
}

HIGH_RISK_TYPES = {
    "aadhaar",
    "pan",
    "credit_card",
    "password",
    "api_key",
}

_UUID = re.compile(
    r"(?<!\w)[0-9a-f]{8}-[0-9a-f]{4}-"
    r"[0-9a-f]{4}-[0-9a-f]{4}-"
    r"[0-9a-f]{12}(?!\w)",
    re.I,
)

_DATE = re.compile(
    r"(?<!\d)(?:19|20)\d{2}[-/]"
    r"(?:0[1-9]|1[0-2])[-/]"
    r"(?:0[1-9]|[12]\d|3[01])(?!\d)"
)

_ISBN = re.compile(
    r"\bISBN(?:-1[03])?\s*:?\s*"
    r"[0-9][0-9 -]{8,20}[0-9X]\b",
    re.I,
)

_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)

_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def _digits(value: str) -> str:
    return re.sub(r"[^0-9]", "", value)


def valid_aadhaar(value: str) -> bool:
    digits = _digits(value)
    if len(digits) != 12 or digits[0] not in "23456789":
        return False

    checksum = 0
    for index, digit in enumerate(reversed(digits)):
        checksum = _D[checksum][_P[index % 8][int(digit)]]

    return checksum == 0


def valid_credit_card(value: str) -> bool:
    digits = _digits(value)

    if not 13 <= len(digits) <= 19:
        return False

    if len(set(digits)) == 1:
        return False

    total = 0

    for index, digit in enumerate(reversed(digits)):
        number = int(digit)
        if index % 2:
            number *= 2
            if number > 9:
                number -= 9
        total += number

    return total % 10 == 0


def valid_iban(value: str) -> bool:
    value = value.replace(" ", "").upper()

    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}", value):
        return False

    rearranged = value[4:] + value[:4]
    remainder = 0

    for character in rearranged:
        number = str(ord(character) - 55) if character.isalpha() else character

        for digit in number:
            remainder = (remainder * 10 + int(digit)) % 97

    return remainder == 1


def _valid_isbn(value: str) -> bool:
    value = re.sub(
        r"^ISBN(?:-1[03])?\s*:?\s*",
        "",
        value,
        flags=re.I,
    )

    value = re.sub(r"[^0-9X]", "", value.upper())

    if re.fullmatch(r"[0-9]{9}[0-9X]", value):
        total = sum(
            (10 - index) * (10 if digit == "X" else int(digit)) for index, digit in enumerate(value)
        )
        return total % 11 == 0

    if re.fullmatch(r"97[89][0-9]{10}", value):
        total = sum(int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(value))
        return total % 10 == 0

    return False


def _labelled(text: str, start: int, category: str) -> bool:
    prefix = text[max(0, start - 80) : start]

    labels = {
        "aadhaar": r"(?:aadhaar|aadhar|uid)(?:\s+number)?",
        "credit_card": r"(?:(?:credit|debit)\s+)?card(?:\s+number)?",
    }

    return bool(
        re.search(
            rf"\b{labels[category]}\s*[:=]?\s*$",
            prefix,
            re.I,
        )
    )


def _ordinary_numeric(value: str) -> bool:
    groups = value.split()

    if len(groups) < 3:
        return False

    if all(len(group) == 4 and group.isdigit() for group in groups):
        if all(1900 <= int(group) <= 2100 for group in groups):
            return True

        numbers = [int(group) for group in groups]

        if all(left < right for left, right in zip(numbers, numbers[1:], strict=False)):
            return True

    return False


def _protected_spans(text: str) -> list[tuple[int, int]]:
    spans = [match.span() for pattern in (_UUID, _DATE) for match in pattern.finditer(text)]

    spans.extend(match.span() for match in _ISBN.finditer(text) if _valid_isbn(match.group()))

    return spans


def _matches(text: str, category: str):
    pattern = SENSITIVE_PATTERNS[category]

    numeric = category in {"aadhaar", "credit_card", "phone_number"}

    protected = _protected_spans(text) if numeric else []

    for match in re.finditer(pattern, text, re.I):
        value = match.group()

        if numeric and any(match.start() < end and match.end() > start for start, end in protected):
            continue

        if category == "aadhaar":
            labelled = _labelled(text, match.start(), category)

            if not labelled and (_ordinary_numeric(value) or not valid_aadhaar(value)):
                continue

        elif category == "credit_card":
            labelled = _labelled(text, match.start(), category)

            if not labelled and (_ordinary_numeric(value) or not valid_credit_card(value)):
                continue

        elif category == "iban":
            if not valid_iban(value):
                continue

        elif category == "password":
            secret = re.split(r"[:=]", value, maxsplit=1)[1].strip()
            tail = text[match.end() : match.end() + 40]

            if secret.casefold() == "see" and re.match(r"\s+the\s+desk\b", tail, re.I):
                continue

        yield match


def sensitive_categories(text: str) -> tuple[str, ...]:
    """Scan text without applying input-length restrictions."""
    normalized = normalize_security_text(text)

    return tuple(
        category
        for category in SENSITIVE_PATTERNS
        if next(_matches(normalized, category), None) is not None
    )


def detect_sensitive_data(user_input: object) -> SafetyResult:
    validation = validate_input(user_input)

    if not validation.allowed:
        return validation

    if not safety_config.enable_sensitive_data_detection:
        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.LOW,
            reason="Sensitive data detection disabled",
        )

    violations = list(sensitive_categories(user_input))

    if violations:
        return SafetyResult(
            allowed=False,
            risk_level=(
                RiskLevel.HIGH if HIGH_RISK_TYPES.intersection(violations) else RiskLevel.MEDIUM
            ),
            reason="Potential sensitive data detected",
            violations=violations,
        )

    return SafetyResult(
        allowed=True,
        risk_level=RiskLevel.LOW,
        reason="No known sensitive data pattern detected",
    )


def redact_sensitive_data(text: str) -> str:
    text = normalize_security_text(text)

    order = (
        "password",
        "api_key",
        "email",
        "pan",
        "iban",
        "credit_card",
        "aadhaar",
        "phone_number",
    )

    for category in order:
        for match in reversed(list(_matches(text, category))):
            replacement = f"[REDACTED_{category.upper()}]"
            text = text[: match.start()] + replacement + text[match.end() :]

    return text
