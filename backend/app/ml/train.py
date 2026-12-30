"""Trains the intent model and shows how good it is."""

import sys
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline, make_pipeline, make_union

from app.ml.dataset import Example, check_rows, load_rows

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


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python -m app.ml.train <file.csv>")
        return 2

    examples, problems = check_rows(load_rows(Path(sys.argv[1])))
    if problems:
        print(f"Fix {len(problems)} problems in the dataset first (run app.ml.dataset)")
        return 1

    training, test = split_examples(examples)
    print(f"Training: {len(training)} rows. Test: {len(test)} rows, locked away for later.\n")

    texts = [example.text for example in training]
    intents = [example.intent for example in training]

    # Train 5 times. Each time, a different fifth is hidden and then predicted.
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    predictions = cross_val_predict(build_model(), texts, intents, cv=folds)
    print(classification_report(intents, predictions))

    print("Wrong answers:")
    for text, intent, prediction in zip(texts, intents, predictions, strict=True):
        if intent != prediction:
            print(f"  {text}\n    correct: {intent}, model said: {prediction}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
