# nlp

**Owner:** P3

**What goes here:** Finds the user's intent from the request text.

**Expected interface:** `IntentClassifier` in `backend/app/core/interfaces.py`

**How to use it:**

```python
classifier = TrainedIntentClassifier()  # once, when the program starts
prediction = classifier.classify("Find the average sales per month")
```

- Train the model first (see `backend/app/ml/README.md`). Without a model file,
  `TrainedIntentClassifier()` raises `ModelUnavailableError`.
- An empty request raises `ValueError`.
- When the confidence is below 0.5, the intent is `unknown`.
- `confidence` is the model's score, not a promise. It is not calibrated.

**Notes:** The intents are the names of P5's workflows. `worker/main.py` gives the model to P5's
agent. Without a model file the worker still starts, and the agent uses its own rules. The API does
not use the classifier yet: it answers tasks with `FileAnswers`.
