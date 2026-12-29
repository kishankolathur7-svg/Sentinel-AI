import pytest

from app.core.mocks import MockEmbedder


def test_mock_embedder_returns_embedding_response():
    embedder = MockEmbedder()

    result = embedder.embed("Python is used for AI")

    assert result.vector == [1.0, 0.0, 0.0]
    assert result.model == "mock"
    assert result.is_mock is True


def test_mock_embedder_rejects_empty_text():
    embedder = MockEmbedder()

    with pytest.raises(ValueError, match="Text cannot be empty"):
        embedder.embed("")


def test_mock_embedder_rejects_whitespace():
    embedder = MockEmbedder()

    with pytest.raises(ValueError, match="Text cannot be empty"):
        embedder.embed("   ")
