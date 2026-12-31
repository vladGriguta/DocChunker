"""
Column names that stand above a table and outside of it.

Financial reports draw no lines between columns and colour every second row.
The coloured rows then look like small tables, and the years above the first
row like a line of text.
"""

from __future__ import annotations

from typing import Any

from docchunker.processors.pdf_layout import _rows as text_lines
from docchunker.processors.pdf_named_tables import Spans, Word, _gap, _height, _Run, _runs
from docchunker.processors.tables import MAX_COLUMN_NAME, MergedCell, _kind
from docchunker.utils.text_utils import reading_order

#: Lines of names above one table, such as "Year ended", "December 31," and "2019".
MAX_LINES = 4


def _is_amount(text: str) -> bool:
    """A number that is no year: it belongs to a row, not to the names."""
    return _kind(text.strip("$€£ ")) in ("number", "interval", "text with amount")


def without_stripes(drawn: list[Any], words: list[Word]) -> list[Any]:
    """The drawn tables without those that are one coloured row of a larger one.

    Such a stripe has a line of amounts right above or below it, in the same columns.
    """
    lines = text_lines(words)

    def is_stripe(table: Any) -> bool:
        if len(table.rows) > 2:
            return False
        left, top, right, bottom = table.bbox
        inside = [i for i, line in enumerate(lines) if top < (line[0]["top"] + line[0]["bottom"]) / 2 < bottom]
        if not inside:
            return False
        own = [run for i in inside for run in _runs(lines[i]) if _is_amount(run.text)]
        for near, line in ((inside[0], inside[0] - 1), (inside[-1], inside[-1] + 1)):
            if not 0 <= line < len(lines):
                continue
            above, below = sorted((near, line))
            if _gap(lines[above], lines[below]) > 1.5 * _height(lines[near]):
                continue
            beside = [run for run in _runs(lines[line]) if _is_amount(run.text) and left < run.x0 < right]
            if beside and own and sum(any(run.x0 < o.x1 and run.x1 > o.x0 for o in own) for run in beside) \
                    >= max(1, 0.6 * min(len(beside), len(own))):
                return True
        return False

    return [table for table in drawn if not is_stripe(table)]


def _over(runs: list[_Run], columns: Spans) -> list[int] | None:
    """Which of the names on a line stands over each column, or None."""
    if len(runs) > len(columns):
        return None
    middles = [(run.x0 + run.x1) / 2 for run in runs]
    places = [min(range(len(runs)), key=lambda i: abs(middles[i] - (x0 + x1) / 2)) for x0, x1 in columns]
    for index, run in enumerate(runs):
        own = [column for column, place in zip(columns, places) if place == index]
        # A name stands over its columns, or in the middle above them.
        if not own or run.x1 < own[0][0] - 2 or run.x0 > own[-1][1] + 2:
            return None
    return places


def names_above(rows: list[list[str]], columns: Spans, top: float,
                words: list[Word]) -> tuple[list[list[str]], list[list[str]], list[Word]]:
    """The rows of names above a table that has none, the title of its first
    rows if it stands in between, and the words of both.

    ``columns`` are the left and right edges of the texts in each column. The
    names are the lines close above the table that stand over its amounts.
    """
    first = next((row for row in rows if any(row[1:])), [])
    amounts = [i for i in range(1, len(columns)) if sum(_is_amount(row[i]) for row in rows) * 2
               > sum(bool(row[i].strip("$€£ ")) for row in rows)]
    if not amounts or not any(_is_amount(first[i]) for i in amounts):
        return [], [], []
    # The sign of a currency may have a column of its own, and the name stands over both.
    signs = {i for i in range(1, len(columns)) if {row[i] for row in rows} <= {"", "$", "€", "£"}}
    spans = [(columns[i - 1][0] if i - 1 in signs and any(row[i - 1] for row in rows) else columns[i][0], columns[i][1])
             for i in amounts]
    lines = [line for line in text_lines(words) if line[0]["bottom"] <= top + 3]
    found: list[list[str]] = []
    title: list[list[str]] = []
    used: list[Word] = []
    limit = 3.0  # there may be a rule between the names and the first row
    for line in reversed(lines[-MAX_LINES:]):
        height = _height(line)
        if top - max(w["bottom"] for w in line) > limit * height:
            break
        runs = _runs(line)
        left = [run for run in runs if run.x1 < spans[0][0] and run.x0 < columns[0][1]]  # "(in thousands)"
        over = [run for run in runs if run not in left]
        if len(left) == 1 and not over and not found and not title and len(left[0].text) <= MAX_COLUMN_NAME:
            title = [[reading_order(left[0].text)] + [""] * (len(columns) - 1)]
            used += line
            top = min(w["top"] for w in line)
            continue
        if len(left) > 1 or not over or any(_is_amount(run.text) or len(run.text) > MAX_COLUMN_NAME for run in runs):
            break
        places = _over(over, spans)
        if places is None:
            break
        names = [""] * len(columns)
        if left:
            names[0] = reading_order(left[0].text)
        for n, (column, place) in enumerate(zip(amounts, places)):
            text = reading_order(over[place].text)
            names[column] = MergedCell(text) if n and places[n - 1] == place else text
        found.insert(0, names)
        used += line
        top, limit = min(w["top"] for w in line), 1.0
    # A single title over all columns names none of them.
    if not found or len(amounts) > 1 and all(len({row[i] for i in amounts}) == 1 for row in found):
        return [], [], []
    return found, title, used
