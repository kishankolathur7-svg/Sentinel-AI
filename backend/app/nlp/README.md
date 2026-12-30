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
- `confidence` is the model's score, not a promise. It is not calibrated.

**Notes:** Nothing calls the classifier yet. P1 and P5 decide whether the API or the worker does.
