import math
import random
import statistics

import pytest

from app.data.csv_table import calculate, group_rows, parse_number, read_table


@pytest.mark.parametrize(
    ("text", "number", "unit"),
    [
        ("12", 12, ""),
        ("-3.5", -3.5, ""),
        ("+4", 4, ""),
        (".5", 0.5, ""),
        ("1,200,000", 1_200_000, ""),
        ("1,20,000.50", 120_000.5, ""),  # the Indian way
        ("₹1,200", 1200, "₹"),
        ("Rs. 500", 500, "₹"),
        ("-$5", -5, "$"),
        ("$-5", -5, "$"),
        ("(500)", -500, ""),
        ("\u2212 7", -7, ""),
        ("12.5%", 12.5, "%"),
        ("1.5e3", 1500, ""),
    ],
)
def test_numbers(text, number, unit):
    assert parse_number(text) == (number, unit)


@pytest.mark.parametrize(
    "text",
    [
        "abc",
        "1,5",
        "12 kg",
        "1-2",
        "--5",
        "-(5)",
        "2026-01-01",
        "1_000",
        "inf",
        "1e999",
        "$5%",
        "٣",
    ],
)
def test_text_that_is_not_a_number(text):
    assert parse_number(text) is None


def test_calculations_match_the_python_library():
    luck = random.Random(1)  # noqa: S311
    for amount in (2, 3, 10, 1001):
        numbers = [luck.uniform(-1e6, 1e6) for _ in range(amount)]
        for operation, expected in {
            "mean": statistics.mean(numbers),
            "median": statistics.median(numbers),
            "std": statistics.stdev(numbers),
            "sum": math.fsum(numbers),
        }.items():
            assert calculate(operation, numbers) == pytest.approx(expected, rel=1e-11)


def test_calculations_with_few_numbers():
    assert calculate("sum", [0.1, 0.2]) == 0.3
    assert calculate("std", [5.0]) is None
    assert calculate("mean", []) is None
    assert calculate("count", []) == 0


@pytest.mark.parametrize(
    "content",
    [
        b"month,sales\nJan,100\nFeb,200\n",
        b"month, sales\nJan, 100\nFeb, 200\n",
        b"month;sales\nJan;100\nFeb;200\n",
        b"month\tsales\r\nJan\t100\r\nFeb\t200\r\n",
        b"\xef\xbb\xbfmonth,sales,\nJan,100,\nFeb,200,\n",
        b"\n\nmonth,sales\n\nJan,100\n,\nFeb,200",
        "month,sales\nJan,100\nFeb,200\n".encode("utf-16"),
        b'month,sales\n"Jan","100"\n"Feb","200"\n',
    ],
)
def test_the_same_table_from_different_programs(content):
    table = read_table(content)

    assert [column.name for column in table.columns] == ["month", "sales"]
    assert table.rows == [["Jan", "100"], ["Feb", "200"]]
    assert table.column("sales").numbers == [100, 200]
    assert table.uneven_rows == 0


def test_text_from_an_old_program():
    assert read_table("shop,sales\ncafé,1\n".encode("cp1252")).rows == [["café", "1"]]


def test_empty_and_wrong_cells_are_counted():
    column = read_table(b"shop,sales\na,100\nb,N/A\nc,\nd,abc\ne,300\nf,-\n").column("sales")

    assert column.kind == "number"
    assert column.numbers == [100, None, None, None, 300, None]
    assert (column.missing, column.invalid) == (3, 1)


def test_rows_that_do_not_fit():
    table = read_table(b"a,b\n1,2,3\n4\n5,6\n5,6\n\n,\n")

    assert table.rows == [["1", "2"], ["4", ""], ["5", "6"], ["5", "6"]]
    assert (table.uneven_rows, table.empty_rows, table.duplicate_rows) == (2, 2, 1)


def test_columns_without_a_name_or_with_the_same_name():
    table = read_table(b"sales,,sales\n1,2,3\n")

    assert [column.name for column in table.columns] == ["sales", "column 2", "sales (2)"]
    assert table.column("sales (2)").numbers == [3]


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (b"v\n1\n2\nx\n", "number"),
        (b"v\nRam\n7\nSita\n", "text"),
        (b"v\n1\nx\n", "text"),
        ("v\n$5\n₹800\n".encode(), "text"),  # cannot be added up
        (b"v\nNA\n-\n", "empty"),
        (b"order_id\n1\n2\n", "label"),
        (b"orderId\n1\n2\n", "label"),
        (b"Roll No\n1\n2\n", "label"),
        (b"v\n007\n12\n", "label"),
        (b"contact\n9876543210\n9876543211\n", "label"),
        (b"password\n1234\n5678\n", "label"),
        (b"Paid\n1\n2\n", "number"),  # "id" is only a part of the word
    ],
)
def test_kinds_of_columns(content, kind):
    assert read_table(content).columns[0].kind == kind


@pytest.mark.parametrize(
    "content", [b"", b" \n ", b",,\n1,2,3\n", b"\xff\xfe\x00", b'a\n"' + b"x" * 200_000]
)
def test_files_that_cannot_be_read(content):
    with pytest.raises(ValueError):
        read_table(content)


def test_a_file_with_too_many_columns():
    with pytest.raises(ValueError, match="1000 columns"):
        read_table(b",".join(b"c%d" % i for i in range(1001)) + b"\n")


def test_groups():
    table = read_table(b"city,sales\nPune,10\nDelhi,5\npune ,30\n,7\nAgra,x\nDelhi,\nPune,20\n")

    totals = {
        group.label: (group.value, group.rows)
        for group in group_rows(table, "city", "sum", "sales")
    }
    assert totals == {"Pune": (60, 3), "Delhi": (5, 2), "(empty)": (7, 1), "Agra": (None, 1)}
    counts = {group.label: group.value for group in group_rows(table, "city", "count")}
    assert counts == {"Pune": 3, "Delhi": 2, "(empty)": 1, "Agra": 1}


@pytest.mark.parametrize(
    ("by", "value"), [("city", None), ("city", "city"), ("x", "sales"), ("city", "x")]
)
def test_groups_that_make_no_sense(by, value):
    with pytest.raises(ValueError):
        group_rows(read_table(b"city,sales\nPune,10\n"), by, "sum", value)
