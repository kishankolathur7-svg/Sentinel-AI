# ml

**Owner:** P3

**What goes here:** Machine learning models and training code.

**Expected interface:** none that the API calls directly.

Run these in the `backend` folder:

```powershell
..\.venv\Scripts\python -m app.ml.dataset ..\datasets\raw\intent_requests.csv
..\.venv\Scripts\python -m app.ml.train ..\datasets\raw\intent_requests.csv
```

The first finds bad rows. The second trains the model and saves `models/intent.joblib`.

## Intent model

- **Method:** TF-IDF on words, word pairs and groups of 3 to 5 letters, then Logistic Regression.
- **Score:** 84% accuracy in 5-fold cross-validation on 320 rows (30 December 2026). The weakest
  numbers are `ask_document` precision (0.69) and `other` recall (0.70).
- **Test rows:** 80 rows are locked away. Add `--final` to score them, once, when the model is done.

**Limits**

- Most examples were written by an AI assistant, so real users will probably get a lower score.
- The five intents are a draft until the team agrees on them.
- It learned English and a little Telugu in English letters. Do not trust it on other languages.

**Notes:** Do not commit model files; `.gitignore` excludes the common types. The Docker image does
not contain a model yet, so the team must agree how it gets there.
