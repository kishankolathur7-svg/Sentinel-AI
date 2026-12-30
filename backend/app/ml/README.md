# ml

**Owner:** P3

**What goes here:** Machine learning models and training code.

**Expected interface:** none that the API calls directly.

Run these in the `backend` folder:

```powershell
..\.venv\Scripts\python -m app.ml.dataset ..\datasets\raw\intent_requests.csv
..\.venv\Scripts\python -m app.ml.train ..\datasets\raw\intent_requests.csv
..\.venv\Scripts\python -m app.ml.compare ..\datasets\raw\intent_requests.csv
```

The first finds bad rows. The second trains the model and saves `models/intent.joblib`. The third
compares algorithms.

## Intent model

**Method:** TF-IDF on words, word pairs and groups of 3 to 5 letters, then Logistic Regression.

**Results** (30 December 2026, 400 examples)

| Check | Accuracy | Average F1 |
|---|---|---|
| 5-fold cross-validation, 320 rows (used to choose settings) | 85% | 0.85 |
| Final test, 80 rows that were locked away | 86% | 0.86 |

| Algorithm | Best average F1 of 20 rounds |
|---|---|
| Always the same intent | 0.063 |
| Random Forest | 0.723 |
| Naive Bayes | 0.786 |
| Logistic Regression | 0.847 |
| Linear SVM | 0.850 |

The difference between the last two is too small to matter. Logistic Regression also gives a
confidence, which is needed to say "I do not know". The same score is reached with a lower `alpha`,
but then the model is too sure about nonsense, so `alpha` is 0.1.

**Confidence:** below 0.5 the classifier answers `unknown`. In cross-validation it then answers 83%
of the requests, and 89% of those answers are right.

**Weakest point:** `document_qa` is chosen too often (precision 0.68 in the final test), mostly for
`general_task` questions such as "what is the weather today?".

**Limits**

- Most examples were written by an AI assistant, and the test rows come from the same file. Real
  users will probably get a lower score. Test it on sentences from real people before relying on it.
- The final test was used on 30 December 2026. If the model changes because of it, collect new test
  rows.
- It learned English and a little Telugu in English letters. It answers `unknown` for most other text.
- The confidence is not calibrated: 0.8 does not mean "right 80% of the time".

**Notes:** Do not commit model files; `.gitignore` excludes the common types. The Docker images do
not contain a model yet, so the team must agree how it gets there.
