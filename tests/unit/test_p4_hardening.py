from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.interfaces import EmbeddingResponse, RetrievedChunk
from app.evaluation.evidence_check import EvidenceQuote, verify_evidence
from app.reliability.exceptions import InvalidResponseError, OperationTimeoutError
from app.reliability.reliable_embedder import ReliableEmbedder
from app.safety.document_privacy import PrivacyAction, validate_document_privacy
from app.safety.structured_output import validate_structured_output


@pytest.mark.parametrize("text", [None, "", "  ", "bad\x00text", 123])
def test_invalid_document(text):
    assert not validate_document_privacy(text).allowed


@pytest.mark.parametrize(
    "text", ["password: example-secret", "PAN ABCDE1234F", "ｐａｓｓｗｏｒｄ：secret"]
)
def test_block_document(text):
    result = validate_document_privacy(text)
    assert result.action == PrivacyAction.BLOCK
    assert result.processed_text is None


@pytest.mark.parametrize("text", ["employee@example.com", "9876543210"])
def test_redact_document(text):
    result = validate_document_privacy(text)
    assert result.action == PrivacyAction.REDACT
    assert result.processed_text is not None
    assert text not in result.processed_text


def test_large_document():
    text = "Annual report. " * 1000
    assert validate_document_privacy(text).processed_text == text
    assert not validate_document_privacy(text, max_chars=10).allowed


@pytest.mark.parametrize(
    "value",
    [
        {"answer": "employee@example.com"},
        {"nested": [{"password": "example-secret"}]},
        {"answer": "bad\x00text"},
        {"value": float("nan")},
        {1: "bad key"},
        {"value": object()},
    ],
)
def test_unsafe_output(value):
    assert not validate_structured_output(value).passed


def test_safe_output():
    assert validate_structured_output({"answer": "Revenue rose", "values": [1, 2]}).passed


def test_cyclic_output():
    value = []
    value.append(value)
    assert not validate_structured_output(value).passed


def test_evidence():
    doc = uuid4()
    chunks = [RetrievedChunk(document_id=doc, text="Revenue rose.", score=1.0)]
    assert verify_evidence([EvidenceQuote(doc, "Revenue rose.")], chunks).passed
    assert not verify_evidence([EvidenceQuote(uuid4(), "Revenue rose.")], chunks).passed
    assert not verify_evidence([EvidenceQuote(doc, "Revenue fell.")], chunks).passed
    assert not verify_evidence([], chunks).passed


def test_embedding_success():
    provider = Mock()
    provider.embed.return_value = EmbeddingResponse(vector=[1.0], model="test", is_mock=True)
    assert ReliableEmbedder(provider).embed("text").vector == [1.0]


def test_embedding_invalid_response():
    provider = Mock()
    provider.embed.return_value = None
    with pytest.raises(InvalidResponseError):
        ReliableEmbedder(provider).embed("text")


def test_embedding_timeout():
    provider = Mock()
    provider.embed.side_effect = TimeoutError()
    with pytest.raises(OperationTimeoutError):
        ReliableEmbedder(provider).embed("text")
