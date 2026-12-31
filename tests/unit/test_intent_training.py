from collections import Counter

from app.ml.dataset import INTENTS, Example
from app.ml.train import build_model, split_examples

EXAMPLES = [Example(f"{intent} request {n}", intent) for intent in INTENTS for n in range(10)]


def test_split_keeps_the_same_mix_of_intents():
    training, test = split_examples(EXAMPLES)

    assert Counter(intent for _, intent in training) == dict.fromkeys(INTENTS, 8)
    assert Counter(intent for _, intent in test) == dict.fromkeys(INTENTS, 2)


def test_no_example_is_in_both_parts():
    training, test = split_examples(EXAMPLES)

    assert not set(training) & set(test)


def test_split_is_the_same_every_time():
    assert split_examples(EXAMPLES) == split_examples(EXAMPLES)


def test_model_learns_from_examples():
    texts = ["summarize this file", "short summary please", "hello bro", "good morning bro"]
    intents = ["document_summarization", "document_summarization", "general_task", "general_task"]

    model = build_model().fit(texts, intents)

    assert list(model.predict(["summary of this file", "hello"])) == [
        "document_summarization",
        "general_task",
    ]
