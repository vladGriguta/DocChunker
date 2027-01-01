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
    ("year", re.compile(r"(19|20)\d\d(\s?[-–/]\s?((19|20)?\d\d))?")),
    ("date", re.compile(r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}")),
    ("range", re.compile(r"[\d.,]+\s?[-–]\s?[\d.,]+\s?%?")),
    ("interval", re.compile(r"[-−]?[\d.]+\s?[,;]\s[-−]?[\d.]+")),
    ("number", re.compile(r"[-+−–]?\s?[€$£]?\s?\.?\d[\d\s.,]*\s?(%|€|\$|£|lei|ron|eur|euro|usd|gbp|kg|m2|mp)?", re.IGNORECASE)),
    # "Card payments - €48.50": the name and the value in one cell
    ("text with amount", re.compile(
        r"\D.*\s[-+]?\s?[€$£]?\d[\d\s.,]*[.,]\d\d\s?(€|\$|£|lei|ron|eur|euro|usd|gbp)?", re.IGNORECASE)),
)


_ONLY_SIGNS = " $€£-–—"

#: What papers write around a number: "<0.001", "4.79±0.37", "0.35**", "2.1 (0.4)"
_SIGNS = re.compile(r"^[<>≤≥=~↑↓]\s?(?=[\d.])|\s?±\s?[\d.,]+|(?<=\d)\s?\*+$|(?<=\d)\s?\([-–\d\s.,;%]+\)$")


def _kind(cell: str) -> str:
    text = _SIGNS.sub("", cell.strip())
    if re.fullmatch(r"\([^()]*\d[^()]*\)", text):
        text = text[1:-1].strip()  # a negative amount, or "(13.8–17.1)"
    return next((name for name, pattern in _KINDS if pattern.fullmatch(text)), "text" if text else "")


def is_value(cell: str) -> bool:
    """A number, a date or a mark for a missing one, and not a name."""
    return _kind(cell) not in ("", "text", "text with amount") or cell.strip().lower() in (
        "-", "–", "—", "*", ":", "..", "...", "n/a", "na")


def has_amount(cell: str) -> bool:
    """A name with its amount: "Card payments - €48.50"."""
    return _kind(cell) == "text with amount"


def _is_long(rows: list[list[str]], index: int) -> bool:
    """Whether a row holds texts too long for column names. Above columns of
    numbers or of "Yes" and "No" they may be longer. The first column holds
    the names of the rows."""
    longest = max(len(cell) for cell in rows[index])
    if longest <= MAX_COLUMN_NAME:
        return False
    names = [cell for cell in rows[index] if any(char.isalnum() for char in cell)]
    if longest > 2 * MAX_COLUMN_NAME or len(rows) < index + 3 or len(names) < 2:
        return True
    below = [is_value(cell) or len(cell) < 15 for row in rows[index + 1:] for cell in row[1:] if cell]
    if not below:  # an empty form has names above it, texts in the first column do not
        return any(row[0] for row in rows[index + 1:])
    return sum(below) < 0.8 * len(below)


def _has_column_names(rows: list[list[str]]) -> bool:
    """False when the first row is content: long texts, or the same kinds of
    values as the row below it ("1 | Pump | 90 lei")."""
    first = rows[0]
    if _is_long(rows, 0):
        return False
    if len(rows) == 1:
        return not any(is_value(cell) for cell in first)
    kinds = [_kind(cell) for cell in first]
    if all(kind in ("", "text") for kind in kinds):
        return True
    below = next((row for row in rows[1:] if any(row[1:])), rows[1])
    # A sign such as "$" or "—" stands in some rows only and says nothing.
    pairs = [(kind, _kind(cell)) for kind, sign, cell in zip(kinds[1:], first[1:], below[1:])
             if cell.strip(_ONLY_SIGNS) and sign.strip(_ONLY_SIGNS)]
    if ("number", "number") in pairs and all(a == b for a, b in pairs):
        return False
    return kinds != [_kind(cell) for cell in rows[1]]


def _names_go_on(rows: list[list[str]], index: int) -> bool:
    """Whether the row below a row of column names holds names as well.

    "Price" across two columns, with "Monthly" and "Annual" under it. Few files
    mark the second row as header. In the other columns the second row must
    have nothing new, and further down there must be other kinds of values than
    names, or cells merged over both rows, to tell it from the first record.
    """
    names, below = rows[index], rows[index + 1]
    merged = [isinstance(cell, MergedCell) for cell in names]
    under = [i for i, (own, following) in enumerate(zip(merged, [*merged[1:], False]))
             if names[i] and (own or following)]
    if all(isinstance(cell, MergedCell) for cell in below[1:]) \
            or any(re.match(r"[^:(]+:\s*\S", cell) for cell in names + below):
        return False  # one text across the table, or "Temperature: 22.4", a name with its value
    records = rows[index + 2:]
    while not below[0] and records and not records[0][0] and not any(map(is_value, records[0])):
        records = records[1:]  # one more row of names
    grouped = bool(under)
    if len(records) > 1 and (grouped or not below[0]) and not _is_long(rows, index + 1) \
            and all(_kind(cell) in ("", "text", "year", "range") for cell in below) and sum(map(bool, below)) > len(below) / 3:
        cells = [cell for row in records for cell in row[1:] if cell]
        if sum(map(is_value, cells)) > 0.8 * len(cells):
            return True  # only names, and below them only values
        if grouped and not names[0] and not below[0] and all(row[0] for row in records):
            return True  # the names of the rows start further down
    if not grouped:
        return False
    if any(_kind(below[i]) not in ("text", "year") for i in under) or _is_long(rows, index + 1):
        return False
    beside = [i for i in range(len(names)) if i not in under]
    if any(names[i] and below[i] and names[i] != below[i] for i in beside):
        return False
    if any(names[i] and names[i] == below[i] for i in beside):
        return True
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
        _name_like_rows(rows)
        return
    name = ""
    for row in records:
        if row[0]:
            name = row[0]
        else:
            row[0] = f"({name})"


def _name_like_rows(rows: list[list[str]]) -> None:
    """The same for single rows that hold the same kinds of values, in the same
    columns, as the last row with a name: "Clothing | North | 134", " | South | 98"."""
    named: list[str] = []
    kinds: list[str] = []
    for row in rows:
        here = [_kind(cell) for cell in row[1:]]
        if row[0] or is_group(row):
            named, kinds = row, here
        elif named and named[0] and here == kinds and here[:1] == ["text"] and sum(map(bool, here)) > 2 \
                and _kind(named[0]) != "number" and len(named[0]) <= MAX_COLUMN_NAME and row[1] != named[1]:
            row[0] = f"({named[0]})"


def without_empty_columns(rows: list[list[str]]) -> list[list[str]]:
    """Leaves out the columns that hold no text of their own in any row. Lines
    drawn twice, or a gap between two columns, look like such a column."""
    kept = [any(cell and not isinstance(cell, MergedCell) for cell in column) for column in zip(*rows)]
    if all(kept) or sum(kept) < 2:
        return rows
    for row in rows:
        row[:] = [cell for cell, keep in zip(row, kept) if keep]
    return rows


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
    if not form and columns > 2 and header_rows < 2 and not _is_long(rows, 0):
        while names < 4 and names + 1 < len(rows) and _names_go_on(rows, names - 1):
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
