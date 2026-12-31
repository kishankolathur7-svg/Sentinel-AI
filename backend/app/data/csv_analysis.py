"""Statistics of a CSV file and the answer to a question about it, for P5's agent.

P4's safety check blocks an answer with more than 20,000 characters, and one that shows an email
address or a phone number. So the results stay small, and personal data is hidden.
"""

from dataclasses import dataclass
from typing import Any

from app.data.csv_question import Question, understand
from app.data.csv_table import Column, Group, Operation, Table, calculate, group_rows, read_table
from app.safety.sensitive_data import sensitive_categories

SHOWN_COLUMNS = 20
SHOWN_SAMPLE_COLUMNS = 8
SHOWN_GROUPS = 30
_GROUPS_IN_TEXT = 10
_LONGEST_TEXT = 40
_HIDDEN = "[hidden]"
_NAMES: dict[Operation, str] = {
    "count": "Number of rows",
    "sum": "Total",
    "mean": "Average",
    "median": "Median",
    "std": "Standard deviation",
    "min": "Lowest value",
    "max": "Highest value",
}


@dataclass(frozen=True)
class CsvAnswer:
    text: str
    # False: the question was not understood, and `text` is an overview of the file.
    answered: bool
    data: dict[str, Any]


def profile(table: Table, *, max_sample_rows: int = 5) -> dict[str, Any]:
    columns = table.columns[:SHOWN_COLUMNS]
    names = [column.name for column in table.columns]
    # A column "password" would be blocked with any value.
    sample = [c for c in columns if not sensitive_categories(f"{c.name}: {_HIDDEN}")]
    sample = sample[:SHOWN_SAMPLE_COLUMNS]
    positions = [names.index(column.name) for column in sample]
    return {
        "row_count": len(table.rows),
        "column_count": len(table.columns),
        "columns": [_safe(column.name) for column in columns],
        "missing_cells": sum(column.missing for column in table.columns),
        "invalid_cells": sum(column.invalid for column in table.columns),
        "empty_rows": table.empty_rows,
        "uneven_rows": table.uneven_rows,
        "duplicate_rows": table.duplicate_rows,
        "missing_by_column": {_safe(c.name): c.missing for c in columns if c.missing},
        "numeric_summary": {_safe(c.name): _summary(c) for c in columns if c.kind == "number"},
        "sample_rows": [
            {
                _safe(column.name): _safe(row[position], column.name)
                for column, position in zip(sample, positions, strict=True)
            }
            for row in table.rows[:max_sample_rows]
        ],
    }


def aggregate(
    table: Table, operation: Operation, value: str | None = None, group_by: str | None = None
) -> dict[str, Any]:
    """One number, or one for every group."""
    result: dict[str, Any] = {
        "operation": operation,
        "value_column": _safe(value) if value is not None else None,
        "group_by": _safe(group_by) if group_by is not None else None,
    }
    if group_by is not None:
        groups = group_rows(table, group_by, operation, value)
        return result | {
            "group_count": len(groups),
            "groups": _listed(groups[:SHOWN_GROUPS], group_by),
        }
    if operation == "count":
        return result | {"value": float(len(table.rows))}
    if value is None or table.column(value).kind != "number":
        raise ValueError(f"'{operation}' needs a column with numbers")
    return result | {"value": _short(calculate(operation, _numbers(table.column(value))))}


def answer(content: bytes, request: str, *, max_sample_rows: int = 5) -> CsvAnswer:
    table = read_table(content)
    data = profile(table, max_sample_rows=max_sample_rows)
    question = understand(request, table) if table.rows else Question("overview")
    if question is None:
        text = "I could not calculate an exact answer to this question. About the file:\n"
        return CsvAnswer(text + _overview(table), False, data)
    if question.kind == "missing":
        return CsvAnswer(_missing(table), True, data)
    if question.kind == "overview":
        return CsvAnswer(_overview(table), True, data)

    results = [_result(table, question, operation) for operation in question.operations]
    data["results"] = [found for _, found in results]
    return CsvAnswer("\n".join([text for text, _ in results] + _notes(table, question)), True, data)


def _result(table: Table, question: Question, operation: Operation) -> tuple[str, dict[str, Any]]:
    unit = table.column(question.value).unit if question.value else ""
    name = _NAMES[operation] + (f" of {_safe(question.value)}" if question.value else "")
    if question.group is None:
        number = (
            calculate(operation, _numbers(table.column(question.value)))
            if question.value
            else float(len(table.rows))
        )
        return f"{name}: {_show(number, unit)}", aggregate(table, operation, question.value)

    groups = group_rows(table, question.group, operation, question.value)
    by = _safe(question.group)
    lines = []
    with_value = [group for group in groups if group.value is not None]
    if question.rank and with_value:
        highest = question.rank == "highest"
        groups = sorted(with_value, key=lambda group: group.value, reverse=highest)
        winners = [
            _safe(group.label, question.group) for group in groups if group.value == groups[0].value
        ]
        shown = ", ".join(winners[:_GROUPS_IN_TEXT])
        more = (
            f" and {len(winners) - _GROUPS_IN_TEXT} more" if len(winners) > _GROUPS_IN_TEXT else ""
        )
        what = name[0].lower() + name[1:]
        lines.append(
            f"The {question.rank} {what} is {_show(groups[0].value, unit)}: {by} {shown}{more}"
        )
    lines.append(f"{name} for each {by}:")
    lines += [
        f"- {_safe(g.label, question.group)}: {_show(g.value, unit)}"
        for g in groups[:_GROUPS_IN_TEXT]
    ]
    if len(groups) > _GROUPS_IN_TEXT:
        lines.append(f"- and {len(groups) - _GROUPS_IN_TEXT} more")
    return "\n".join(lines), {
        "operation": operation,
        "value_column": _safe(question.value) if question.value else None,
        "group_by": by,
        "group_count": len(groups),
        "groups": _listed(groups[: SHOWN_GROUPS // len(question.operations)], question.group),
    }


def _notes(table: Table, question: Question) -> list[str]:
    notes = []
    if question.only_number_column:
        notes.append(f"I used {_safe(question.value)}, the only column with numbers.")
    if question.ignored:
        notes.append(f"I did not use these words: {', '.join(map(_safe, question.ignored))}.")
    if question.value:
        column = table.column(question.value)
        if skipped := column.missing + column.invalid:
            notes.append(
                f"{skipped:,} of {len(table.rows):,} rows were left out: {column.missing:,} "
                f"without a value and {column.invalid:,} with text instead of a number."
            )
    if table.duplicate_rows:
        notes.append(f"{table.duplicate_rows:,} rows are repeated. They were counted too.")
    return notes


def _overview(table: Table) -> str:
    names = ", ".join(_safe(column.name) for column in table.columns[:_GROUPS_IN_TEXT])
    more = ", ..." if len(table.columns) > _GROUPS_IN_TEXT else ""
    lines = [f"{len(table.rows):,} rows and {len(table.columns):,} columns ({names}{more})."]
    numeric = [column for column in table.columns if column.kind == "number"]
    for column in numeric[:_GROUPS_IN_TEXT]:
        numbers = _numbers(column)
        parts = [
            f"{_NAMES[operation].lower()} {_show(calculate(operation, numbers), column.unit)}"
            for operation in ("mean", "median", "min", "max")
        ]
        lines.append(f"- {_safe(column.name)}: {', '.join(parts)}")
    lines.append(_missing(table))
    if invalid := sum(column.invalid for column in table.columns):
        lines.append(f"Cells with text in a column of numbers: {invalid:,}.")
    if table.duplicate_rows:
        lines.append(f"Repeated rows: {table.duplicate_rows:,}.")
    return "\n".join(lines)


def _missing(table: Table) -> str:
    found = sorted((c for c in table.columns if c.missing), key=lambda c: -c.missing)
    if not found:
        return "Empty cells: none."
    shown = ", ".join(f"{_safe(c.name)} {c.missing:,}" for c in found[:_GROUPS_IN_TEXT])
    more = ", ..." if len(found) > _GROUPS_IN_TEXT else ""
    return f"Empty cells: {sum(c.missing for c in found):,} ({shown}{more})."


def _summary(column: Column) -> dict[str, float | None]:
    numbers = _numbers(column)
    operations: tuple[Operation, ...] = ("count", "sum", "mean", "median", "std", "min", "max")
    found = {operation: _short(calculate(operation, numbers)) for operation in operations}
    return found | {"missing": float(column.missing), "invalid": float(column.invalid)}


def _numbers(column: Column) -> list[float]:
    return [number for number in column.numbers if number is not None]


def _listed(groups: list[Group], by: str) -> list[dict[str, Any]]:
    return [{"group": _safe(g.label, by), "value": _short(g.value), "rows": g.rows} for g in groups]


def _short(number: float | None) -> float | None:
    """For `data`. The text of an answer always has the number."""
    if number is None:
        return None
    number = round(number, 4) if abs(number) >= 1 else float(f"{number:.4g}")
    # P4 takes 9876543210 for a phone number, also in 0.9876543210, and blocks the whole answer.
    return None if sensitive_categories(str(number)) else number


def _show(number: float | None, unit: str) -> str:
    if number is None:
        return "not enough numbers"
    # The commas also keep P4's check from taking a large total for a phone number.
    size = abs(number)
    text = f"{size:,.2f}".rstrip("0").rstrip(".") if size >= 0.01 or not size else f"{size:.3g}"
    if size >= 1e15:
        text = f"{size:.6g}"
    before, after = ("", unit) if unit == "%" else (unit, "")
    return f"{'-' if number < 0 else ''}{before}{text}{after}"


def _safe(text: str, name: str = "") -> str:
    """Short text on one line, without personal data."""
    text = " ".join(text.split())
    # P4 checks "name: value" as well: 1234 is a password in the column "password".
    if sensitive_categories(text) or (name and sensitive_categories(f"{name}: {text}")):
        return _HIDDEN
    return text if len(text) <= _LONGEST_TEXT else text[: _LONGEST_TEXT - 1] + "…"
