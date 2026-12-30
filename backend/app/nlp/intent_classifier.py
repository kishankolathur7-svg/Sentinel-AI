"""Finds what the user wants. Matches `IntentClassifier` in `app/core/interfaces.py`."""

from pathlib import Path

import joblib

from app.core.interfaces import IntentPrediction
from app.ml.train import MODEL_PATH
from app.nlp.preprocessing import normalize_text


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
        """Raises ValueError when the request is empty."""
        scores = self._model.predict_proba([normalize_text(request)])[0]
        best = scores.argmax()
        return IntentPrediction(
            intent=str(self._model.classes_[best]),
            confidence=float(scores[best]),
            is_mock=False,
        )
