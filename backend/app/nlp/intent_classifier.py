"""Finds what the user wants. Matches `IntentClassifier` in `app/core/interfaces.py`."""

from pathlib import Path

import joblib

from app.core.interfaces import IntentPrediction
from app.ml.train import MODEL_PATH
from app.nlp.preprocessing import normalize_text

# The intent when the model is not sure. P5's agent then chooses a workflow with its own rules.
UNKNOWN_INTENT = "unknown"
# `app.ml.train` prints what other values would do. P5's WorkflowSelector uses the same limit.
MIN_CONFIDENCE = 0.5


class ModelUnavailableError(Exception):
    """There is no trained model yet, or its file cannot be read."""


class TrainedIntentClassifier:
    """Create it once when the program starts, because loading the file is slow."""

    def __init__(self, path: Path = MODEL_PATH) -> None:
        try:
            # Only load files our own team trained: opening a joblib file can run code.
            saved = joblib.load(path)
            self._model, self.version = saved["model"], saved["version"]
        except Exception as exc:
            raise ModelUnavailableError(
                f"Cannot load {path}. Train the model first with app.ml.train"
            ) from exc

    def classify(self, request: str) -> IntentPrediction:
        """`confidence` is always the score of the best guess, also when the intent is unknown.

        Raises ValueError when the request is empty.
        """
        scores = self._model.predict_proba([normalize_text(request)])[0]
        best = scores.argmax()
        confidence = float(scores[best])
        intent = str(self._model.classes_[best]) if confidence >= MIN_CONFIDENCE else UNKNOWN_INTENT
        return IntentPrediction(intent=intent, confidence=confidence, is_mock=False)
