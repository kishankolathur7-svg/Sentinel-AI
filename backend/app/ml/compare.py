"""Compares algorithms and settings for the intent model. Takes a few minutes at most.

Run it in the `backend` folder:

python -m app.ml.compare ../datasets/raw/intent_requests.csv
"""

import sys
from pathlib import Path

from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, RepeatedStratifiedKFold
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from app.ml.dataset import check_rows, load_rows
from app.ml.train import SEED, build_model, split_examples

# Each algorithm, with the settings to try.
CANDIDATES = {
    "Always the same intent": (DummyClassifier(), {}),
    "Naive Bayes": (MultinomialNB(), {"model__alpha": [0.1, 0.3, 1.0]}),
    "Random Forest": (RandomForestClassifier(random_state=SEED), {}),
    "Linear SVM": (LinearSVC(), {"model__C": [0.3, 1, 3]}),
    "Logistic Regression": (
        LogisticRegression(max_iter=2000),
        {"model__alpha": [1, 0.3, 0.1, 0.03]},
    ),
}


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python -m app.ml.compare <file.csv>")
        return 2

    examples, problems = check_rows(load_rows(Path(sys.argv[1])))
    if problems:
        print(f"Fix {len(problems)} problems in the dataset first (run app.ml.dataset)")
        return 1

    training, _ = split_examples(examples)  # the test rows stay locked away
    texts, intents = map(list, zip(*training, strict=True))
    folds = RepeatedStratifiedKFold(n_splits=5, n_repeats=4, random_state=SEED)

    print("Average F1 score of 20 rounds (1.0 is perfect)")
    for name, (model, settings) in CANDIDATES.items():
        features = build_model()[0]  # the same TF-IDF step for everyone
        pipeline = Pipeline([("features", features), ("model", model)])
        search = GridSearchCV(pipeline, settings, scoring="f1_macro", cv=folds)
        search.fit(texts, intents)
        print(f"  {name}: {search.best_score_:.3f}  {search.best_params_}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
