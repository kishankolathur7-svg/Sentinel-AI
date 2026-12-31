from pathlib import Path

import pytest

from app.ml.dataset import INTENTS, check_rows, load_rows

DATASET = Path(__file__).parents[2] / "datasets" / "raw" / "intent_requests.csv"


def write_csv(folder, content):
    path = folder / "data.csv"
    path.write_text(content, encoding="utf-8")
    return path


def test_a_good_row_is_cleaned_and_kept():
    examples, problems = check_rows([{"text": "  Hello  BRO ", "intent": "general_task"}])

    assert examples == [("hello bro", "general_task")]
    assert problems == []


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"text": "   ", "intent": "general_task"}, "Row 2: the text is empty"),
        ({"text": "hi", "intent": "othr"}, "Row 2: unknown intent 'othr'"),
        ({"text": "hi", "intent": None}, "Row 2: needs exactly 2 columns"),
    ],
)
def test_bad_rows_are_reported(row, message):
    examples, problems = check_rows([row])

    assert examples == []
    assert problems[0].startswith(message)


def test_duplicates_are_found_after_cleaning():
    rows = [
        {"text": "Hello", "intent": "general_task"},
        {"text": " hello ", "intent": "general_task"},
    ]

    assert check_rows(rows)[1] == ["Row 3: duplicate of row 2"]


def test_same_text_with_two_intents_is_reported():
    rows = [
        {"text": "make it short", "intent": "document_summarization"},
        {"text": "make it short", "intent": "general_task"},
    ]

    assert check_rows(rows)[1] == ["Row 3: different intent than row 2"]


def test_a_comma_without_quotes_is_reported(tmp_path):
    path = write_csv(tmp_path, "text,intent\nHi, summarize this,document_summarization\n")

    assert "needs exactly 2 columns" in check_rows(load_rows(path))[1][0]


def test_wrong_columns_are_refused(tmp_path):
    path = write_csv(tmp_path, "text,label\nhi,general_task\n")

    with pytest.raises(ValueError, match="Expected columns"):
        load_rows(path)


def test_our_dataset_has_no_problems():
    examples, problems = check_rows(load_rows(DATASET))

    assert problems == []
    assert {example.intent for example in examples} == set(INTENTS)
