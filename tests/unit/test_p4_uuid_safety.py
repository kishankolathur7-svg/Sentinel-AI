from hashlib import sha256
from uuid import UUID

import pytest

from app.safety.sensitive_data import (
    detect_sensitive_data,
    redact_sensitive_data,
)

KNOWN_UUID = "86d35403-5397-4691-930f-a0ed18491f62"


def test_reported_uuid_false_positive():
    assert detect_sensitive_data(KNOWN_UUID).allowed
    assert redact_sensitive_data(KNOWN_UUID) == KNOWN_UUID


def test_seeded_uuid_regression():
    for index in range(5000):
        digest = sha256(str(index).encode()).digest()
        value = str(UUID(bytes=digest[:16], version=4))
        assert detect_sensitive_data(value).allowed, value
        assert redact_sensitive_data(value) == value


@pytest.mark.parametrize(
    "card",
    [
        "4111111111111111",
        "4111 1111 1111 1111",
        "4111-1111-1111-1111",
    ],
)
def test_uuid_does_not_hide_credit_card(card):
    text = f"Document {KNOWN_UUID}; card {card}"
    result = detect_sensitive_data(text)

    assert not result.allowed
    assert "credit_card" in result.violations

    redacted = redact_sensitive_data(text)
    assert KNOWN_UUID in redacted
    assert card not in redacted


@pytest.mark.parametrize("label", ["password", "api_key"])
def test_uuid_credentials_remain_sensitive(label):
    text = f"{label}={KNOWN_UUID}"
    result = detect_sensitive_data(text)

    assert not result.allowed
    assert label in result.violations
    assert KNOWN_UUID not in redact_sensitive_data(text)


def test_uuid_does_not_hide_email():
    text = f"{KNOWN_UUID} contact test@example.com"

    assert "email" in detect_sensitive_data(text).violations
    assert "test@example.com" not in redact_sensitive_data(text)
