import pytest

from app.rag.chunking import chunk_text


def test_splits_text_into_chunks():
    result = chunk_text("one two three four five six", chunk_size=3, overlap=1)

    assert result == [
        "one two three",
        "three four five",
        "five six",
    ]


def test_empty_text_returns_empty_list():
    assert chunk_text("") == []


def test_whitespace_returns_empty_list():
    assert chunk_text("   \n  ") == []


def test_rejects_invalid_chunk_size():
    with pytest.raises(ValueError):
        chunk_text("hello", chunk_size=0)


def test_rejects_invalid_overlap():
    with pytest.raises(ValueError):
        chunk_text("hello", chunk_size=5, overlap=5)
