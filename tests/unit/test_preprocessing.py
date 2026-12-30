import pytest

from app.nlp.preprocessing import normalize_text


def test_spaces_and_capitals_are_made_consistent():
    assert normalize_text("  Find   the\nAVERAGE sales ") == "find the average sales"


def test_punctuation_is_kept():
    assert normalize_text("Why did sales drop?!") == "why did sales drop?!"


def test_telugu_text_is_not_damaged():
    assert normalize_text("అమ్మకాలు  చూపించు") == "అమ్మకాలు చూపించు"


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_empty_text_is_refused(text):
    with pytest.raises(ValueError):
        normalize_text(text)


def test_a_number_is_refused():
    with pytest.raises(TypeError):
        normalize_text(42)
