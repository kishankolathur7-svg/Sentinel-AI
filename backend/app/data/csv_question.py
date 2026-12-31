"""Find out which calculation somebody asks for, with rules and no AI.

A wrong number is worse than no number. So when a request has something that the rules do not know,
such as a filter ("in June", "above 500"), the answer is `None`.
"""

from dataclasses import dataclass
from typing import Literal

from app.data.csv_table import Operation, Table, words_of

_OPERATIONS: dict[str, Operation] = {
    "average": "mean",
    "avg": "mean",
    "mean": "mean",
    "median": "median",
    "deviation": "std",
    "std": "std",
    "stdev": "std",
    "count": "count",
    "many": "count",
    "number": "count",
    "sum": "sum",
    "total": "sum",
    "much": "sum",
}


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "xes", "sses")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _words(text: str) -> frozenset[str]:
    return frozenset(map(_singular, text.split()))


_HIGH = _words("best biggest greatest highest largest max maximum more most top")
_LOW = _words("fewest least less lowest min minimum smallest worst")
_GROUP_WORDS = _words("across by each every per")
_EMPTY = _words("missing empty blank")
# These words do not change the answer.
_FILLER = _words(
    "a all an and are at calculate can check cell column compare compute csv data dataset did do "
    "entry file find for from generate get give got group has have how i in is it list make me my "
    "na of on our out please record row sheet show standard table tell that the their them there "
    "these this to us value was we were what which wise with you your"
)
_OVERVIEW = _words(
    "about analyse analysis analyze analytics describe detail explain explore insight key overview "
    "profile statistic stat summarise summarize summary understand uploaded"
)
# These words ask for something that the rules cannot do.
_UNKNOWN = _words(
    "above after before below between change common correlation decrease different difference "
    "distribution down drop duplicate during except exclude excluding first forecast graph growth "
    "increase last late less more not only outlier over percent percentage plot predict rank rate "
    "ratio relation share since sort than trend twice under unique unusual until up when where who "
    "whose why within without "
    "january february march april may june july august september october november december "
    "jan feb mar apr jun jul aug sep sept oct nov dec "
    "monday tuesday wednesday thursday friday saturday sunday today yesterday tomorrow"
)


@dataclass(frozen=True)
class Question:
    kind: Literal["calculate", "missing", "overview"]
    operations: tuple[Operation, ...] = ()
    value: str | None = None
    group: str | None = None
    # "Which month has the most sales?" asks for the best group only.
    rank: Literal["highest", "lowest"] | None = None
    # The request does not name a column with numbers, but the file has only one.
    only_number_column: bool = False
    # Words that were not used. The person must see them.
    ignored: tuple[str, ...] = ()


def understand(request: str, table: Table) -> Question | None:
    words = [_singular(word) for word in words_of(request)]
    columns = _find_columns(words, table)
    free = [word for position, word in enumerate(words) if position not in columns]

    if _EMPTY.intersection(free):
        rest = set(free) - _EMPTY - _FILLER - _OPERATIONS.keys()
        return None if rest or columns else Question("missing")
    if not columns and set(free) <= _FILLER | _OVERVIEW:
        return Question("overview")

    group, asks_which = _group(words, columns, table)
    if group is None and not {"which", *_GROUP_WORDS}.isdisjoint(free):
        return None  # "per week" without a column "week"

    calculation = _calculation(words, free, asks_which)
    if calculation is None:
        return None
    operations, rank = calculation

    known = _FILLER | _GROUP_WORDS | _HIGH | _LOW | _OPERATIONS.keys()
    ignored = [word for word in dict.fromkeys(free) if word not in known]
    # A word that was not used can be a filter. With a group the person sees what was calculated
    # for every part; without one, a wrong number would look right.
    if ignored and group is None:
        return None
    if any(word in _UNKNOWN or word.isdigit() or len(word) == 1 for word in ignored):
        return None
    if _in_the_data(set(ignored), table):
        return None  # "sales per city for cancelled orders"

    named = [name for name in dict.fromkeys(columns.values()) if name != group]
    if operations == ("count",):
        if not named:
            return Question("calculate", operations, None, group, rank, False, tuple(ignored))
        operations = ("sum",)  # "how many orders per city", with a column "orders"
    value, only = _value(named, table)
    if value is None:
        return None
    return Question("calculate", operations, value, group, rank, only, tuple(ignored))


def _calculation(
    words: list[str], free: list[str], asks_which: bool
) -> tuple[tuple[Operation, ...], Literal["highest", "lowest"] | None] | None:
    operations = _operations(free)
    high, low = not _HIGH.isdisjoint(free), not _LOW.isdisjoint(free)
    if asks_which:
        if high == low or len(operations) > 1:
            return None
        return operations or ("sum",), "highest" if high else "lowest"
    if high or low:
        # "The highest average" needs "which", and "more than" is a filter.
        if operations or {"more", "less"}.intersection(free):
            return None
        return (("min",) if low else ()) + (("max",) if high else ()), None
    # The second try is for "total" in a file with a column "Total".
    operations = operations or _operations(words)
    return (operations, None) if operations else None


def _operations(words: list[str]) -> tuple[Operation, ...]:
    found = dict.fromkeys(_OPERATIONS[word] for word in words if word in _OPERATIONS)
    if "count" in found:  # "the total number of orders"
        found.pop("sum", None)
        return tuple(found) if len(found) == 1 else ()
    return tuple(found)


def _find_columns(words: list[str], table: Table) -> dict[int, str]:
    """The position of every word that names a column."""
    names = {
        column.name: [_singular(word) for word in words_of(column.name)] for column in table.columns
    }
    found: dict[int, str] = {}
    for name, parts in sorted(names.items(), key=lambda item: -len(item[1])):
        for start in range(len(words) - len(parts) + 1):
            span = range(start, start + len(parts))
            if parts and words[start : start + len(parts)] == parts and not found.keys() & span:
                found |= dict.fromkeys(span, name)
    # "revenue" also means the column "Net Revenue", if there is no other one.
    ordinary = _FILLER | _GROUP_WORDS | _HIGH | _LOW | _OPERATIONS.keys()
    for position, word in enumerate(words):
        if position not in found and word not in ordinary:
            matches = [name for name, parts in names.items() if word in parts]
            if len(matches) == 1:
                found[position] = matches[0]
    return found


def _group(words: list[str], columns: dict[int, str], table: Table) -> tuple[str | None, bool]:
    """The column to group by, and whether the person asks for one group ("which city ...")."""
    every, which = set(), set()
    for position, name in columns.items():
        before = _before(words, position, columns)
        if before in _GROUP_WORDS or words[position + 1 : position + 2] == ["wise"]:
            every.add(name)
        elif before in {"which", "what"} and table.column(name).kind != "number":
            which.add(name)
    if len(every | which) != 1:
        return None, False
    return (every | which).pop(), not every


def _before(words: list[str], position: int, columns: dict[int, str]) -> str | None:
    """The word in front of a column name."""
    name = columns[position]
    position -= 1
    while position >= 0 and (columns.get(position) == name or words[position] in {"the", "of"}):
        position -= 1
    return words[position] if position >= 0 else None


def _value(named: list[str], table: Table) -> tuple[str | None, bool]:
    if len(named) > 1:  # "the total of the amount": a column can have the name "Total"
        named = [name for name in named if _singular(name.casefold()) not in _OPERATIONS]
    if named:
        only_one = len(named) == 1 and table.column(named[0]).kind == "number"
        return (named[0] if only_one else None), False
    numbers = [column.name for column in table.columns if column.kind == "number"]
    return (numbers[0], True) if len(numbers) == 1 else (None, False)


def _in_the_data(words: set[str], table: Table) -> bool:
    if not words:
        return False
    for position, column in enumerate(table.columns):
        if column.kind in ("text", "label"):
            for cell in {row[position] for row in table.rows}:
                if words.intersection(map(_singular, words_of(cell))):
                    return True
    return False
