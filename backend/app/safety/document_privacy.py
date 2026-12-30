"""Conservative pre-embedding privacy screening; not comprehensive DLP."""

import re
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum

from app.safety.security_normalization import normalize_security_text
from app.safety.sensitive_data import HIGH_RISK_TYPES, SENSITIVE_PATTERNS, redact_sensitive_data


class PrivacyAction(StrEnum):
    ALLOW = "allow"
    REDACT = "redact"
    BLOCK = "block"


@dataclass(frozen=True)
class PrivacyResult:
    action: PrivacyAction
    violations: tuple[str, ...] = ()
    processed_text: str | None = field(default=None, repr=False)

    @property
    def allowed(self) -> bool:
        return self.action != PrivacyAction.BLOCK


def sensitive_categories(text: str) -> tuple[str, ...]:
    normalized = normalize_security_text(text)
    return tuple(k for k, p in SENSITIVE_PATTERNS.items() if re.search(p, normalized, re.I))


def validate_document_privacy(text: object, *, max_chars: int = 1_000_000) -> PrivacyResult:
    if type(max_chars) is not int or max_chars <= 0:
        raise ValueError("Invalid document limit")
    if not isinstance(text, str) or not text.strip() or "\x00" in text:
        return PrivacyResult(PrivacyAction.BLOCK, ("invalid_document",))
    if len(text) > max_chars:
        return PrivacyResult(PrivacyAction.BLOCK, ("document_too_large",))
    normalized = unicodedata.normalize("NFKC", text)
    if len(normalized) > max_chars:
        return PrivacyResult(PrivacyAction.BLOCK, ("document_too_large",))
    screened = normalize_security_text(normalized)
    categories = sensitive_categories(screened)

    if categories and screened != normalized:
        return PrivacyResult(
            PrivacyAction.BLOCK,
            ("obfuscated_sensitive_data", *categories),
        )

    if not categories:
        return PrivacyResult(PrivacyAction.ALLOW, processed_text=text)
    if HIGH_RISK_TYPES.intersection(categories):
        return PrivacyResult(PrivacyAction.BLOCK, categories)
    redacted = redact_sensitive_data(normalized)
    if sensitive_categories(redacted):
        return PrivacyResult(PrivacyAction.BLOCK, categories)
    return PrivacyResult(PrivacyAction.REDACT, categories, redacted)
