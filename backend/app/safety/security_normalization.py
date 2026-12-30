"""Normalize text for security screening, not factual evaluation."""

import unicodedata


def normalize_security_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)

    return "".join(character for character in normalized if unicodedata.category(character) != "Cf")
