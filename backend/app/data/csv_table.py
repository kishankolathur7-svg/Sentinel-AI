"""Read a CSV file as a table and calculate with it. No AI: the same file gives the same numbers."""

import csv
import io
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.safety.sensitive_data import sensitive_categories

MAX_COLUMNS = 1000
# Written instead of a value. Compared in small letters.
MISSING = frozenset({"", "-", "--", "?", "n/a", "na", "nan", "nil", "none", "null", "#n/a"})
# Numbers that name something. Their sum or average means nothing.
_LABEL_WORDS = frozenset(
    "aadhaar aadhar account code day id ids index mobile month phone pin pincode postcode quarter "
    "roll serial sno uid uuid week year zip zipcode".split()
)
_CURRENCIES = {"rs": "₹", "rs.": "₹", "inr": "₹", "usd": "$", "eur": "€", "gbp": "£"}
_NUMBER = re.compile(
    r"(?P<minus>[-+]?) ?(?P<currency>[₹$€£]|rs\.?|inr|usd|eur|gbp)? ?(?P<minus2>[-+]?)"
    # 1200, 1,200,000 and 1,20,000. Not 1,5: that can be 1.5 or a mistake.
    r"(?P<digits>[0-9]{1,3}(?:,[0-9]{2,3})*,[0-9]{3}(?:\.[0-9]*)?|[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
    r"(?P<power>e[-+]?[0-9]{1,3})? ?(?P<percent>%?)",
    re.IGNORECASE,
)

Kind = Literal["number", "label", "text", "empty"]
Operation = Literal["count", "sum", "mean", "median", "std", "min", "max"]


@dataclass(frozen=True)
class Column:
    name: str
    # "label" is a number that names something, such as a phone number or a year.
    kind: Kind
    # One for every row. None where the cell is empty or not a number.
    numbers: list[float | None]
    missing: int
    # Cells with text in a column of numbers.
    invalid: int
    unit: str = ""


@dataclass(frozen=True)
class Table:
    columns: list[Column]
    rows: list[list[str]]
    # Lines without any value. They are not in `rows`.
    empty_rows: int
    # Rows with more or fewer cells than the header.
    uneven_rows: int
    # Rows that are exactly the same as an earlier one. They are counted like any other row.
    duplicate_rows: int

    def column(self, name: str) -> Column:
        for column in self.columns:
            if column.name == name:
                return column
        raise ValueError(f"There is no column '{name}'")


@dataclass(frozen=True)
class Group:
    label: str
    # None when the group has no numbers.
    value: float | None
    rows: int


def read_table(content: bytes) -> Table:
    header, *lines = _read_lines(content)
    # Programs often write a comma after the last cell.
    while header and not header[-1]:
        header.pop()
    if not header:
        raise ValueError("CSV file has no header row")
    if len(header) > MAX_COLUMNS:
        raise ValueError(f"CSV file has more than {MAX_COLUMNS} columns")

    rows = []
    empty = uneven = 0
    width = len(header)
    for line in lines:
        if not any(line):
            empty += 1
            continue
        if len(line) < width or any(line[width:]):
            uneven += 1
        rows.append((line + [""] * (width - len(line)))[:width])

    names = _unique_names(header)
    return Table(
        columns=[_column(name, [row[i] for row in rows]) for i, name in enumerate(names)],
        rows=rows,
        empty_rows=empty,
        uneven_rows=uneven,
        duplicate_rows=len(rows) - len(set(map(tuple, rows))),
    )


def is_missing(cell: str) -> bool:
    return cell.casefold() in MISSING


def parse_number(cell: str) -> tuple[float, str] | None:
    """The number and its unit (a currency, % or nothing), or None when this is not a number."""
    text = cell.replace("\u2212", "-")  # the minus sign of Word and Excel
    in_brackets = text.startswith("(") and text.endswith(")")  # (500) is -500 in accounting
    match = _NUMBER.fullmatch(text[1:-1].strip() if in_brackets else text)
    if match is None:
        return None
    signs = [match["minus"], match["minus2"], "-" if in_brackets else ""]
    if sum(sign != "" for sign in signs) > 1:
        return None
    number = float(match["digits"].replace(",", "") + (match["power"] or ""))
    if abs(number) > 1e100:  # its square would not fit
        return None
    currency = (match["currency"] or "").casefold()
    if currency and match["percent"]:
        return None
    return -number if "-" in signs else number, _CURRENCIES.get(currency, currency) or match[
        "percent"
    ]


def calculate(operation: Operation, numbers: list[float]) -> float | None:
    """None when there are too few numbers."""
    if operation == "count":
        return float(len(numbers))
    if not numbers or (operation == "std" and len(numbers) < 2):
        return None
    return _tidy(_CALCULATIONS[operation](numbers))


def group_rows(
    table: Table, by: str, operation: Operation, value: str | None = None
) -> list[Group]:
    """One result for every different value of the column `by`, in the order of the file.

    `count` counts rows. All others need a `value` column with numbers.
    """
    if operation != "count" and (value is None or table.column(value).kind != "number"):
        raise ValueError(f"'{operation}' needs a column with numbers")
    position = [column.name for column in table.columns].index(table.column(by).name)
    values = table.column(value).numbers if value is not None else [None] * len(table.rows)

    labels: dict[str, str] = {}
    counts: dict[str, int] = {}
    numbers: dict[str, list[float]] = {}
    for row, number in zip(table.rows, values, strict=True):
        label = "(empty)" if is_missing(row[position]) else " ".join(row[position].split())
        key = label.casefold()  # "north" and "North" are the same
        labels.setdefault(key, label)
        counts[key] = counts.get(key, 0) + 1
        found = numbers.setdefault(key, [])
        if number is not None:
            found.append(number)
    return [
        Group(
            label,
            float(counts[key]) if operation == "count" else calculate(operation, numbers[key]),
            counts[key],
        )
        for key, label in labels.items()
    ]


def words_of(name: str) -> list[str]:
    """`orderValue`, `order_value` and `Order Value` have the same words."""
    split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return re.findall(r"[^\W_]+", split.casefold())


def _read_lines(content: bytes) -> list[list[str]]:
    # PostgreSQL cannot store the null character.
    text = _decode(content).replace("\0", "")
    if not text.strip():
        raise ValueError("CSV file is empty")
    text = text.lstrip("\r\n")
    try:
        # The separator that finds the most columns in the header. A comma wins a draw.
        separator = max(
            ",;\t|", key=lambda mark: len(next(csv.reader(io.StringIO(text), delimiter=mark), []))
        )
        reader = csv.reader(io.StringIO(text), delimiter=separator, skipinitialspace=True)
        return [[cell.strip() for cell in line] for line in reader]
    except csv.Error as exc:
        raise ValueError("Could not parse the CSV file") from exc


def _decode(content: bytes) -> str:
    # The same as `app.rag.extraction`, and "Unicode text" from Excel.
    utf16 = content.startswith((b"\xff\xfe", b"\xfe\xff"))
    for encoding in ("utf-16",) if utf16 else ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV file encoding is not supported")


def _unique_names(header: list[str]) -> list[str]:
    names: list[str] = []
    for position, cell in enumerate(header, start=1):
        name = first = " ".join(cell.split()) or f"column {position}"
        number = 2
        while name in names:
            name = f"{first} ({number})"
            number += 1
        names.append(name)
    return names


def _column(name: str, cells: list[str]) -> Column:
    present = [cell for cell in cells if not is_missing(cell)]
    parsed = [None if is_missing(cell) else parse_number(cell) for cell in cells]
    numbers = [found[0] if found else None for found in parsed]
    amount = sum(number is not None for number in numbers)
    units = {found[1] for found in parsed if found} - {""}
    missing = len(cells) - len(present)

    kind: Kind = "text"
    if not present:
        kind = "empty"
    # A few bad cells are mistakes. Half of them or more means it is no column of numbers.
    # Dollars and rupees cannot be added up.
    elif amount * 2 > len(present) and len(units) <= 1:
        kind = "label" if _names_something(name, present) else "number"
    if kind != "number":
        return Column(name, kind, [None] * len(cells), missing, 0)
    return Column(name, kind, numbers, missing, len(present) - amount, next(iter(units), ""))


def _names_something(name: str, cells: list[str]) -> bool:
    words = words_of(name)
    if _LABEL_WORDS.intersection(words) or words[-1:] == ["no"]:
        return True
    if sensitive_categories(f"{name}: x"):  # a password
        return True
    if any(re.fullmatch(r"0[0-9]+", cell) for cell in cells):  # 007 is not seven
        return True
    return all(sensitive_categories(cell) for cell in cells[:20])  # phone or card numbers


def _mean(numbers: list[float]) -> float:
    return math.fsum(numbers) / len(numbers)


def _median(numbers: list[float]) -> float:
    ordered = sorted(numbers)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def _std(numbers: list[float]) -> float:
    """For a sample (n - 1), like STDEV in Excel."""
    mean = _mean(numbers)
    return math.sqrt(math.fsum((n - mean) ** 2 for n in numbers) / (len(numbers) - 1))


def _tidy(number: float) -> float:
    """0.30000000000000004 becomes 0.3."""
    return float(f"{number:.12g}")


_CALCULATIONS: dict[str, Callable[[list[float]], float]] = {
    "sum": math.fsum,
    "mean": _mean,
    "median": _median,
    "std": _std,
    "min": min,
    "max": max,
}
