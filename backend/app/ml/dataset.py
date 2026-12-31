"""Loads the intent dataset and finds bad rows before training."""

import csv
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from app.nlp.preprocessing import normalize_text

# The names of the workflows of P5 (backend/app/workflows/selector.py).
INTENTS = (
    "document_summarization",
    "document_qa",
    "csv_analysis",
    "report_generation",
    "general_task",
)
COLUMNS = ["text", "intent"]


class Example(NamedTuple):
    text: str
    intent: str


def load_rows(path: Path) -> list[dict]:
    """Read the CSV file. Stop at once if the columns are wrong."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != COLUMNS:
            raise ValueError(f"Expected columns {COLUMNS}, found {reader.fieldnames}")
        return list(reader)


def check_rows(rows: list[dict]) -> tuple[list[Example], list[str]]:
    """Return (good examples, problems). Bad rows are reported, never fixed silently."""
    examples = []
    problems = []
    seen = {}

    # Row 1 is the heading, so the first example is row 2.
    for number, row in enumerate(rows, start=2):
        if None in row or None in row.values():
            problems.append(f"Row {number}: needs exactly 2 columns (is a comma not in quotes?)")
            continue

        try:
            text = normalize_text(row["text"])
        except ValueError:
            problems.append(f"Row {number}: the text is empty")
            continue

        intent = row["intent"].strip()
        if intent not in INTENTS:
            problems.append(f"Row {number}: unknown intent '{intent}'")
            continue

        if text in seen:
            first_number, first_intent = seen[text]
            kind = "duplicate of" if intent == first_intent else "different intent than"
            problems.append(f"Row {number}: {kind} row {first_number}")
            continue

        seen[text] = (number, intent)
        examples.append(Example(text, intent))

    return examples, problems


def main() -> int:
    """Print a report. The exit code is 1 when there are problems."""
    if len(sys.argv) != 2:
        print("Usage: python -m app.ml.dataset <file.csv>")
        return 2

    examples, problems = check_rows(load_rows(Path(sys.argv[1])))

    print(f"Good rows: {len(examples)}")
    counts = Counter(example.intent for example in examples)
    for intent in INTENTS:
        print(f"  {intent}: {counts[intent]}")

    print(f"Problems: {len(problems)}")
    for problem in problems:
        print(f"  {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
