"""Trains the intent model, shows how good it is and saves it.

Run it in the `backend` folder:

python -m app.ml.train ../datasets/raw/intent_requests.csv
"""

import argparse
import hashlib
import sys
from pathlib import Path

import joblib
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline, make_pipeline, make_union

from app.ml.dataset import Example, check_rows, load_rows

# Git ignores this file, so everyone trains their own copy.
MODEL_PATH = Path(__file__).parent / "models" / "intent.joblib"
# A fixed seed gives the same "random" split every time.
SEED = 42


def split_examples(examples: list[Example]) -> tuple[list[Example], list[Example]]:
    """Return (training, test). The test part is 20% and keeps the same mix of intents."""
    return train_test_split(
        examples,
        test_size=0.2,
        random_state=SEED,
        stratify=[example.intent for example in examples],
    )


def build_model() -> Pipeline:
    """Text goes in, TF-IDF turns it into numbers, and Logistic Regression picks an intent."""
    features = make_union(
        TfidfVectorizer(ngram_range=(1, 2)),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)),
    )
    return make_pipeline(features, LogisticRegression(max_iter=1000))


def save_model(model: Pipeline, version: str, path: Path = MODEL_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "version": version, "sklearn": sklearn.__version__}, path)


def print_scores(texts: list[str], intents: list[str], predictions: list[str]) -> None:
    print(classification_report(intents, predictions, zero_division=0))
    print("Wrong answers:")
    for text, intent, prediction in zip(texts, intents, predictions, strict=True):
        if intent != prediction:
            print(f"  {text}\n    correct: {intent}, model said: {prediction}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dataset", type=Path)
    parser.add_argument(
        "--final", action="store_true", help="also score the locked test rows (do this once)"
    )
    options = parser.parse_args()

    examples, problems = check_rows(load_rows(options.dataset))
    if problems:
        print(f"Fix {len(problems)} problems in the dataset first (run app.ml.dataset)")
        return 1

    training, test = split_examples(examples)
    print(f"Training: {len(training)} rows. Test: {len(test)} rows, locked away.\n")
    texts, intents = map(list, zip(*training, strict=True))

    # Train 5 times. Each time, a different fifth is hidden and then predicted.
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    print_scores(texts, intents, cross_val_predict(build_model(), texts, intents, cv=folds))

    model = build_model().fit(texts, intents)
    if options.final:
        print("\n=== FINAL TEST ===")
        test_texts, test_intents = map(list, zip(*test, strict=True))
        print_scores(test_texts, test_intents, model.predict(test_texts))

    # The version changes whenever the training data changes.
    version = hashlib.sha256(repr(training).encode()).hexdigest()[:12]
    save_model(model, version)
    print(f"\nSaved model {version} to {MODEL_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
