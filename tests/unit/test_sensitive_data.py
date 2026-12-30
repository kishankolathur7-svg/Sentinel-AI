import time

import pytest

from app.safety.schemas import RiskLevel
from app.safety.sensitive_data import (
    detect_sensitive_data,
    redact_sensitive_data,
)


def test_safe_input():
    result = detect_sensitive_data("Generate a sales report")
    assert result.allowed is True


@pytest.mark.parametrize(
    "text, category",
    [
        ("Email: user@example.com", "email"),
        ("Phone: +91 98765 43210", "phone_number"),
        ("Aadhaar: 2345 6789 0123", "aadhaar"),
        ("PAN: ABCDE1234F", "pan"),
        ("Card: 4111 1111 1111 1111", "credit_card"),
        ("password=Example123", "password"),
        ("api_key=example_secret", "api_key"),
    ],
)
def test_sensitive_data_detection(text, category):
    result = detect_sensitive_data(text)

    assert result.allowed is False
    assert category in result.violations


def test_high_risk():
    result = detect_sensitive_data("password=Example123")
    assert result.risk_level == RiskLevel.HIGH


def test_medium_risk():
    result = detect_sensitive_data("user@example.com")
    assert result.risk_level == RiskLevel.MEDIUM


def test_multiple_sensitive_values():
    result = detect_sensitive_data("user@example.com password=Example123")

    assert "email" in result.violations
    assert "password" in result.violations


def test_email_redaction():
    result = redact_sensitive_data("Contact user@example.com")

    assert result == "Contact [REDACTED_EMAIL]"


def test_password_redaction():
    result = redact_sensitive_data("password=Example123")

    assert result == "[REDACTED_PASSWORD]"


def test_multiple_redactions():
    result = redact_sensitive_data("user@example.com password=Example123")

    assert "user@example.com" not in result
    assert "Example123" not in result
    assert "[REDACTED_EMAIL]" in result
    assert "[REDACTED_PASSWORD]" in result


def test_safe_text_unchanged():
    text = "Generate a report"

    assert redact_sensitive_data(text) == text


def test_empty_input():
    result = detect_sensitive_data("")
    assert result.allowed is False


def test_invalid_input_type():
    result = detect_sensitive_data(None)
    assert result.allowed is False


def test_detection_disabled(monkeypatch):
    from app.safety.config import safety_config

    monkeypatch.setattr(safety_config, "enable_sensitive_data_detection", False)

    result = detect_sensitive_data("user@example.com")

    assert result.allowed is True


def test_a_long_text_without_spaces_is_checked_quickly():
    started = time.perf_counter()
    assert redact_sensitive_data("a." * 50_000) == "a." * 50_000
    assert time.perf_counter() - started < 5
