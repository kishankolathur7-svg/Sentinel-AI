"""Cleans request text before a model reads it."""

import re
import unicodedata


def normalize_text(text: str) -> str:
    """Return the text in one consistent form. Punctuation is kept."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s+", " ", text).strip().lower()

    if not text:
        raise ValueError("text is empty")
    return text
