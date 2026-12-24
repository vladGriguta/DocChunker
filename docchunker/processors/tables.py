"""Decides what the first rows of a table are, for every input format."""

from __future__ import annotations

import re
from typing import Any


class MergedCell(str):
    """Text of a merged cell, repeated in another column that it covers."""


class TableRow(list):  # type: ignore[type-arg]
    """Cells of a row that know the page they are on."""

    def __init__(self, cells: list[str], page: int):
        super().__init__(cells)
        self.page = page


#: The text of a cell merged over several rows is repeated in each of them, so
#: that every row is complete, but not when it is longer than this.
MAX_REPEATED_CELL = 200


def repeat_below(text: str) -> str:
    """What the next row shows of a cell that covers it too."""
    return text if len(text) <= MAX_REPEATED_CELL else ""


#: Column names are short. A longer first row is content, for example in a
#: contract laid out in two languages side by side.
MAX_COLUMN_NAME = 60

_KINDS = (
    ("year", re.compile(r"(19|20)\d\d")),
    ("date", re.compile(r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}")),
    ("range", re.compile(r"[\d.,]+\s?[-–]\s?[\d.,]+\s?%?")),
    ("number", re.compile(r"[-+]?\s?[€$£]?\s?\d[\d\s.,]*\s?(%|€|\$|£|lei|ron|eur|euro|usd|gbp|kg|m2|mp)?", re.IGNORECASE)),
    # "Card payments - €48.50": the name and the value in one cell
    ("text with amount", re.compile(
        r"\D.*\s[-+]?\s?[€$£]?\d[\d\s.,]*[.,]\d\d\s?(€|\$|£|lei|ron|eur|euro|usd|gbp)?", re.IGNORECASE)),
)


def _kind(cell: str) -> str:
    text = cell.strip()
    return next((name for name, pattern in _KINDS if pattern.fullmatch(text)), "text" if text else "")


def _has_column_names(rows: list[list[str]]) -> bool:
    """False when the first row is content: long texts, or the same kinds of
    values as the row below it ("1 | Pump | 90 lei")."""
    first = rows[0]
    if any(len(cell) > MAX_COLUMN_NAME for cell in first):
        return False
    if len(rows) > 1:
        kinds = [_kind(cell) for cell in first]
        if any(kind not in ("", "text") for kind in kinds) and kinds == [_kind(cell) for cell in rows[1]]:
            return False
    return True


def _names_go_on(rows: list[list[str]], index: int) -> bool:
    """Whether the row below a row of column names holds names as well.

    "Price" across two columns, with "Monthly" and "Annual" under it. Few files
    mark the second row as header. In the other columns the second row must
    have nothing new, and further down there must be other kinds of values than
    names, or cells merged over both rows, to tell it from the first record.
    """
    names, below = rows[index], rows[index + 1]
    merged = [isinstance(cell, MergedCell) for cell in names]
    under = [i for i, (own, following) in enumerate(zip(merged, [*merged[1:], False])) if own or following]
    if not under or all(isinstance(cell, MergedCell) for cell in below[1:]):
        return False
    if any(re.search(r":\s*\S", cell) for cell in names + below):
        return False  # "Temperature: 22.4" is a name with its value
    if any(_kind(below[i]) not in ("text", "year") or len(below[i]) > MAX_COLUMN_NAME for i in under):
        return False
    beside = [i for i in range(len(names)) if i not in under]
    if any(names[i] and below[i] and names[i] != below[i] for i in beside):
        return False
    if any(names[i] and names[i] == below[i] for i in beside):
        return True
    records = rows[index + 2:]
    return any(sum(_kind(row[i]) not in ("", "text", "year") for row in records) > len(records) / 2 for i in under)


def is_group(row: list[str]) -> bool:
    """One short name across the whole row: it heads the rows below it."""
    return len(row) > 1 and all(isinstance(cell, MergedCell) for cell in row[1:]) \
        and len(row[0]) <= MAX_COLUMN_NAME and _kind(row[0]) == "text" and not row[0].endswith((".", ":", ";"))


def _name_groups(rows: list[list[str]]) -> None:
    """Add the name of its group to every row, when it is written only once.

    In "Europe | Team", " | Business" the second row belongs to Europe too. An
    empty cell can also mean that there is no value, so the name is added only
    when nothing else is missing from any row, and marked as coming from above.
    """
    records = [row for row in rows if any(row) and not is_group(row)]
    first = [row[0] for row in records]
    names = [name for name in first if name]
    if len(records) < 4 or not first[0] or len(set(names)) < max(2, len(names)) \
            or len(names) > len(records) / 2 or any(not all(row[1:]) for row in records) \
            or any(isinstance(cell, MergedCell) for row in records for cell in row) \
            or any(_kind(name) == "number" or len(name) > MAX_COLUMN_NAME for name in names):
        return
    name = ""
    for row in records:
        if row[0]:
            name = row[0]
        else:
            row[0] = f"({name})"


def table_element(rows: list[list[str]], level: int, header_rows: int = 0,
                  form: bool = False) -> dict[str, Any]:
    """A table as a document element.

    Args:
        rows: Cell texts by row, all rows equally long.
        level: Level of the heading above the table.
        header_rows: How many of the first rows the file marks as header.
        form: Whether each row is a label and its value, without column names.
    """
    count, columns = len(rows), max(len(row) for row in rows)
    title = ""
    if len(rows) > 1 and columns > 1 and rows[0][0] and \
            all(isinstance(cell, MergedCell) for cell in rows[0][1:]):
        # One cell across the whole first row is a title. The names, if any,
        # are in the row below.
        title, rows = rows[0][0], rows[1:]
        header_rows -= 1

    names = max(header_rows, 1)
    if not form and columns > 2 and header_rows < 2 and not any(len(cell) > MAX_COLUMN_NAME for cell in rows[0]):
        while names < 3 and names + 1 < len(rows) and _names_go_on(rows, names - 1):
            names += 1
        if names > 1:
            header_rows = names

    header: list[str]
    if form:
        rows, header = [[f"{row[0].rstrip().rstrip(':')}: {row[1]}"] for row in rows], []
    elif columns == 2 and header_rows < 1 and \
            sum(row[0].rstrip().endswith(":") for row in rows) >= max(2, len(rows) / 2):
        # A form: "Name:" on the left, the value on the right.
        rows = [[" ".join(cell for cell in row if cell)] for row in rows]
        header = []
    elif columns > 1 and 1 < header_rows < len(rows):
        # "Price" above "net" and "gross" gives "Price net" and "Price gross".
        header = [" ".join(dict.fromkeys(filter(None, names))) for names in zip(*rows[:header_rows])]
        rows = rows[header_rows:]
    elif columns > 1 and (header_rows > 0 or _has_column_names(rows)):
        header, rows = rows[0], rows[1:]
    else:
        header = []
    if header:
        rows = [row for row in rows if any(row)]
        if header[0]:
            _name_groups(rows)

    return {
        "type": "table",
        "level": level,
        "num_rows": count,  # including title and header
        "num_cols": columns,
        "title": title,
        "header": header,
        "data_rows": [row for row in rows if any(row)],
    }
