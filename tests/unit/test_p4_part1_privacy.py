import pytest

from app.safety.document_privacy import (
    PrivacyAction,
    validate_document_privacy,
)
from app.safety.output_validator import validate_output
from app.safety.sensitive_data import (
    detect_sensitive_data,
    redact_sensitive_data,
    sensitive_categories,
    valid_aadhaar,
    valid_credit_card,
    valid_iban,
)


@pytest.mark.parametrize(
    "text",
    [
        "2021 2022 2023",
        "1200 1350 1400 1500",
        "2024-01-05 2024-02-05",
        "86d35403-5397-4691-930f-a0ed18491f62",
        "ISBN: 978-0-306-40615-7",
        "Password: see the desk",
        "January revenue was 15000",
    ],
)
def test_normal_document_not_blocked(text):
    assert not sensitive_categories(text)
    assert detect_sensitive_data(text).allowed
    assert validate_output(text).allowed
    assert validate_document_privacy(text).action == PrivacyAction.ALLOW
    assert redact_sensitive_data(text) == text


@pytest.mark.parametrize(
    "text, category",
    [
        ("Card: 4111 1111 1111 1111", "credit_card"),
        ("4111111111111111", "credit_card"),
        ("Aadhaar: 2345 6789 0123", "aadhaar"),
        ("password=Example123", "password"),
        ("api_key=example_secret", "api_key"),
        ("user@example.com", "email"),
        ("ABCDE1234F", "pan"),
        ("+91 98765 43210", "phone_number"),
    ],
)
def test_sensitive_detection_consistency(text, category):
    assert category in sensitive_categories(text)
    assert not detect_sensitive_data(text).allowed
    assert not validate_output(text).allowed
    assert text not in redact_sensitive_data(text)


def test_credit_card_checksum():
    assert valid_credit_card("4111111111111111")
    assert not valid_credit_card("4111111111111112")


def test_aadhaar_checksum():
    prefix = "23456789012"

    candidates = [prefix + str(digit) for digit in range(10)]

    valid = [candidate for candidate in candidates if valid_aadhaar(candidate)]

    assert len(valid) == 1
    assert "aadhaar" in sensitive_categories(valid[0])


def test_iban_privacy():
    value = "GB82 WEST 1234 5698 7654 32"

    assert valid_iban(value)
    assert "iban" in sensitive_categories(value)

    result = validate_document_privacy(value)

    assert result.action == PrivacyAction.REDACT
    assert value not in result.processed_text


def test_uuid_does_not_hide_credentials():
    value = "86d35403-5397-4691-930f-a0ed18491f62"
    text = "api_key=" + value

    assert "api_key" in sensitive_categories(text)
    assert value not in redact_sensitive_data(text)


def test_email_length_boundary():
    value = "a" * 64 + "@example.com"

    assert "email" in sensitive_categories(value)


def test_long_email_like_input():
    text = "a." * 50000

    assert not sensitive_categories(text)


def test_document_with_real_card_is_blocked():
    result = validate_document_privacy("Revenue: 15000\nCard: 4111 1111 1111 1111")

    assert result.action == PrivacyAction.BLOCK
