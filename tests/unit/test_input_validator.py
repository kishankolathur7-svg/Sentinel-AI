
from backend.app.safety.input_validator import validate_input
from backend.app.safety.config import safety_config


def test_valid_input():
    result = validate_input("Generate a sales report")
    assert result.allowed is True


def test_empty_input():
    result = validate_input("")
    assert result.allowed is False
    assert "empty_input" in result.violations


def test_whitespace_input():
    result = validate_input("   ")
    assert result.allowed is False


def test_invalid_input_type():
    result = validate_input(12345)
    assert result.allowed is False


def test_long_input():
    text = "A" * (safety_config.max_input_length + 1)
    result = validate_input(text)
    assert result.allowed is False


def test_null_character():
    result = validate_input("Hello\x00World")
    assert result.allowed is False


def test_maximum_allowed_length():
    text = "A" * safety_config.max_input_length
    result = validate_input(text)
    assert result.allowed is True
