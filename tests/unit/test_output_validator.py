import pytest
from backend.app.safety.config import safety_config
from backend.app.safety.output_validator import (
    validate_output,
)
from backend.app.safety.schemas import RiskLevel


@pytest.mark.parametrize(
    "output",
    [
        "Your report has been generated successfully.",
        "Machine learning is a branch of AI.",
        "The request has been approved.",
        "Welcome to Sentinel AI.",
    ],
)
def test_valid_output(output):
    result = validate_output(output)

    assert result.allowed is True
    assert result.risk_level == RiskLevel.LOW


@pytest.mark.parametrize(
    "output",
    [
        "",
        "   ",
        "\n\t",
    ],
)
def test_empty_output(output):
    result = validate_output(output)

    assert result.allowed is False
    assert "empty_output" in result.violations


@pytest.mark.parametrize(
    "output",
    [
        None,
        123,
        [],
        {},
    ],
)
def test_invalid_output_type(output):
    result = validate_output(output)

    assert result.allowed is False
    assert "invalid_output_type" in result.violations


def test_output_too_long():
    output = "A" * (safety_config.max_output_length + 1)

    result = validate_output(output)

    assert result.allowed is False
    assert "output_too_long" in result.violations


def test_maximum_allowed_output_length():
    output = "A" * safety_config.max_output_length

    result = validate_output(output)

    assert result.allowed is True


def test_output_longer_than_input_limit():
    output = "A" * 15000

    result = validate_output(output)

    assert result.allowed is True


def test_null_character():
    result = validate_output("Hello\x00World")

    assert result.allowed is False
    assert "invalid_output_characters" in result.violations


@pytest.mark.parametrize(
    "output, category",
    [
        ("Contact user@example.com", "email"),
        ("Phone: +91 98765 43210", "phone_number"),
        ("Aadhaar: 2345 6789 0123", "aadhaar"),
        ("PAN: ABCDE1234F", "pan"),
        ("Card: 4111 1111 1111 1111", "credit_card"),
        ("password=Example123", "password"),
        ("api_key=example_secret", "api_key"),
    ],
)
def test_sensitive_output(output, category):
    result = validate_output(output)

    assert result.allowed is False
    assert result.risk_level == RiskLevel.HIGH
    assert f"output_sensitive_{category}" in result.violations


def test_multiple_sensitive_values():
    result = validate_output("user@example.com password=Example123")

    assert result.allowed is False
    assert "output_sensitive_email" in result.violations
    assert "output_sensitive_password" in result.violations


def test_sensitive_detection_disabled(monkeypatch):

    monkeypatch.setattr(safety_config, "enable_sensitive_data_detection", False)

    result = validate_output("password=Example123")

    assert result.allowed is True
