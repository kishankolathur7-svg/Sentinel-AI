import pytest

from app.core.interfaces import IntentClassifier
from app.ml.train import build_model, save_model
from app.nlp.intent_classifier import ModelUnavailableError, TrainedIntentClassifier


@pytest.fixture
def classifier(tmp_path) -> IntentClassifier:
    texts = ["summarize this file", "short summary please", "hello bro", "good morning bro"]
    intents = ["summarize_document", "summarize_document", "other", "other"]
    path = tmp_path / "models" / "intent.joblib"
    save_model(build_model().fit(texts, intents), "test-version", path)
    return TrainedIntentClassifier(path)


def test_it_returns_a_real_prediction(classifier):
    prediction = classifier.classify("  SUMMARY of this   file")

    assert prediction.intent == "summarize_document"
    assert 0.5 < prediction.confidence <= 1
    assert prediction.is_mock is False


def test_the_version_is_saved_with_the_model(classifier):
    assert classifier.version == "test-version"


@pytest.mark.parametrize("request_text", ["అమ్మకాలు చూపించు", "😀", "a" * 4000])
def test_unusual_text_does_not_crash(classifier, request_text):
    assert 0 <= classifier.classify(request_text).confidence <= 1


def test_empty_text_is_refused(classifier):
    with pytest.raises(ValueError):
        classifier.classify("   ")


def test_a_missing_model_gives_a_clear_error(tmp_path):
    with pytest.raises(ModelUnavailableError, match="Train the model first"):
        TrainedIntentClassifier(tmp_path / "missing.joblib")


def test_a_damaged_model_gives_a_clear_error(tmp_path):
    path = tmp_path / "intent.joblib"
    path.write_bytes(b"not a model")
    with pytest.raises(ModelUnavailableError):
        TrainedIntentClassifier(path)
