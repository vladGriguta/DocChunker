"""
Tables found by their column names.

Invoices, orders and statements often have no lines between columns, names over
several lines and descriptions that wrap. Empty strips do not separate their
columns. What such a table always has is a line of names with values standing
below them, so the names say where the columns are and the values where a row
begins.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from statistics import median
from typing import Any

from docchunker.processors.pdf_layout import _names_above as names_above
from docchunker.processors.pdf_layout import _rows as text_lines
from docchunker.processors.pdf_layout import join_lines
from docchunker.processors.tables import is_value
from docchunker.utils.text_utils import reading_order

Word = dict[str, Any]
Stroke = dict[str, Any]
Spans = list[tuple[float, float]]  # left and right edge of each column
#: "20 Stk", "19 %", "4,55 €", "3 m²": an amount with its unit.
_AMOUNT = re.compile(r"[-+(]?\s?[€$£]?\s?\d[\d.,'’ ]*\)?\s?(?:[^\W\d_]{1,5}[²³.]?|\W{1,2})?(?:\(s\)|\([^\W\d_]{1,3}\))?")


#: "Invoice:", or "Price: 15.00" with its value, is not the name of a column.
_LABEL = re.compile(r":$|\w\s?:\s?[-\d]")


@dataclass
class _Run:
    """Words that stand together on a line."""
    words: list[Word]

    @property
    def x0(self) -> float:
        return float(self.words[0]["x0"])

    @property
    def x1(self) -> float:
        return float(self.words[-1]["x1"])

    @property
    def text(self) -> str:
        return " ".join(w["text"] for w in self.words)

    @property
    def has_value(self) -> bool:
        return is_value(self.text) or _AMOUNT.fullmatch(self.text) is not None


def _height(line: list[Word]) -> float:
    return float(max(w["bottom"] - w["top"] for w in line))


def _gap(above: list[Word], below: list[Word]) -> float:
    return float(min(w["top"] for w in below) - max(w["bottom"] for w in above))


def _runs(line: list[Word]) -> list[_Run]:
    runs = [_Run([line[0]])]
    for left, right in zip(line, line[1:]):
        if right["x0"] - left["x1"] > 0.7 * _height([left, right]):
            runs.append(_Run([right]))
        else:
            runs[-1].words.append(right)
    return runs


def _is_names(line: list[Word]) -> bool:
    """Whether a line can hold column names: short texts that stand apart."""
    runs = _runs(line)
    return len(runs) >= 3 and all(
        len(run.words) <= 4 and len(run.text) <= 40 and any(c.isalpha() for c in run.text)
        and not run.has_value and not _LABEL.search(run.text) for run in runs)


def _spans(lines: list[list[Word]]) -> Spans:
    """Where the names stand. The parts of one name overlap from line to line."""
    spans: Spans = []
    for run in sorted((run for line in lines for run in _runs(line)), key=lambda run: run.x0):
        if spans and run.x0 < spans[-1][1] - 1:
            spans[-1] = (spans[-1][0], max(spans[-1][1], run.x1))
        else:
            spans.append((run.x0, run.x1))
    return spans


def _nearest(spans: Spans, x0: float, x1: float) -> int:
    """The name above a text, or else the one with the closest edge."""
    def distance(i: int) -> tuple[float, float]:
        start, end = spans[i]
        return min(max(start, x0) - min(end, x1), 0.0), max(start - x1, x0 - end, 0.0)
    return min(range(len(spans)), key=distance)


def _cells(line: list[Word], spans: Spans) -> list[list[_Run]]:
    """The texts of a line by column."""
    height = _height(line)
    cells: list[list[_Run]] = [[] for _ in spans]
    for run in _runs(line):
        # Two values may stand closer together than the words of a name.
        parts = [_Run([run.words[0]])]
        for left, right in zip(run.words, run.words[1:]):
            apart = right["x0"] - left["x1"] > 0.4 * height
            if apart and right["text"][:1].isdigit() and any(c.isdigit() for c in parts[-1].text) \
                    and _nearest(spans, left["x0"], left["x1"]) != _nearest(spans, right["x0"], right["x1"]):
                parts.append(_Run([right]))
            else:
                parts[-1].words.append(right)
        for part in parts:
            first = part.words[0]
            # A long text belongs to the column in which it starts.
            column = _nearest(spans, part.x0, part.x1) if part.has_value else _nearest(spans, first["x0"], first["x1"])
            if cells[column] and column + 1 < len(spans) and part.x1 > spans[column + 1][0]:
                column += 1  # one text for each column
            cells[column].append(part)
    return cells


def _header(lines: list[list[Word]], index: int) -> tuple[int, int] | None:
    """The first line of the names around ``index``, and the first row below."""
    height = _height(lines[index])
    title = 0  # a line between the names and the rows, such as the number of a contract
    end = index + 1
    while end < len(lines) and end < index + 5:
        gap = _gap(lines[end - 1], lines[end])
        if gap > (3 if title else 2.5) * height:
            return None
        runs = _runs(lines[end])
        values = sum(run.has_value for run in runs)
        if values >= 2 and values >= 0.5 * (len(runs) - 1):
            break
        if gap > 0.6 * height and not title and len(runs) == 1 and len(runs[0].words) <= 6:
            title = end
        elif gap > 0.6 * height or values:
            return None
        end += 1
    else:
        return None
    return _upper_part(lines, index), title or end


def _upper_part(lines: list[list[Word]], index: int) -> int:
    """The first line of names that take several lines."""
    height = _height(lines[index])
    start = index
    left, right = lines[index][0]["x0"], lines[index][-1]["x1"]
    while start and start > index - 4 and _gap(lines[start - 1], lines[start]) < 0.4 * height:
        above = _runs(lines[start - 1])
        # The upper part of a name stands over it, not a title over all.
        if any(run.has_value or run.x1 - run.x0 > 0.3 * (right - left) or run.text.endswith(":") for run in above) \
                or above[0].x0 < left - 2 or _height(lines[start - 1]) > 1.15 * height:
            break
        start -= 1
    return start


def _levels(strokes: list[Stroke], left: float, right: float) -> list[float]:
    """Heights of the lines drawn across most of a table, often in pieces."""
    pieces = sorted((s["top"], s["x0"], s["x1"]) for s in strokes
                    if s["bottom"] - s["top"] < 2 and s["x1"] > left and s["x0"] < right)
    levels: list[list[tuple[float, float, float]]] = []
    for piece in pieces:
        if levels and piece[0] - levels[-1][0][0] < 2:
            levels[-1].append(piece)
        else:
            levels.append([piece])
    return [level[0][0] for level in levels
            if sum(min(x1, right) - max(x0, left) for _, x0, x1 in level) > 0.8 * (right - left)]


def named_tables(words: list[Word], strokes: list[Stroke], height: float,
                 before: Spans | None = None) -> list[dict[str, Any]]:
    """The tables of a page. ``before`` says where the columns stood of a table
    at the end of the previous page: it may go on here without its names."""
    lines = text_lines(words)
    tables = []
    index = 0
    if before:
        first = _goes_on(lines, before)
        table = _table(lines, first, first, strokes, before) if first is not None else None
        if table is not None:
            index = table.pop("end")
            tables.append(table)
    while index < len(lines):
        table = None
        if _is_names(lines[index]):
            found = _header(lines, index)
            if found:
                table = _table(lines, *found, strokes)
            elif lines[index][0]["top"] > 0.5 * height:
                table = _only_names(lines, index, height)
        if table is None:
            index += 1
            continue
        index = table.pop("end")
        tables.append(table)
    return tables


def _goes_on(lines: list[list[Word]], spans: Spans) -> int | None:
    """The first line of the rest of a table whose names are on another page."""
    for number, line in enumerate(lines[:12]):
        if _is_names(line) and _header(lines, number):
            return None
        cells = _cells(line, spans)
        reach = 1.5 * _height(line)
        inside = all(run.x0 > spans[i][0] - reach or run.x1 < spans[i][1] + reach
                     for i, runs in enumerate(cells) for run in runs)
        if inside and all(len(runs) < 2 for runs in cells) and sum(runs[0].has_value for runs in cells if runs) >= 2 \
                and line[-1]["x1"] < spans[-1][1] + reach:
            # The end of a row that was cut stands above it.
            while number and _gap(lines[number - 1], lines[number]) < 2.5 * _height(line) and all(
                    any(abs(run.x0 - start) < reach for start, _ in spans) for run in _runs(lines[number - 1])):
                number -= 1
            return number
    return None


def _only_names(lines: list[list[Word]], index: int, height: float) -> dict[str, Any] | None:
    """Names at the end of a page, with all of their rows on the next one."""
    size = _height(lines[index])
    end = index + 1
    while end < len(lines) and _gap(lines[end - 1], lines[end]) < 0.6 * size:
        end += 1
    if end < len(lines) and lines[end][0]["top"] < 0.9 * height or len(_runs(lines[index])) < 4:
        return None
    start = _upper_part(lines, index)
    runs = _runs(lines[index])
    if start and _gap(lines[start - 1], lines[start]) < size \
            or median(b.x0 - a.x1 for a, b in zip(runs, runs[1:])) < 1.2 * size:
        return None  # a line of a text, stretched to the margin
    return _as_table(lines, _spans(lines[start:end]), [], start, end, end)


def _named_spans(names: list[list[Word]], body: list[list[Word]]) -> Spans | None:
    """The columns below the names, or None when the values do not fit them.

    Two texts below one name, row after row, are two columns. One of them has
    no name, as the first column often does, or two names stand close together.
    """
    spans = _spans(names)
    rows = [runs for runs in map(_runs, body) if sum(run.has_value for run in runs) >= 2]
    if len(spans) < 3 or not rows:
        return None
    height = _height(names[0])
    found = list(spans)
    for index, (start, end) in enumerate(spans):
        pairs = [(a, b) for runs in rows for a, b in zip(runs, runs[1:])
                 if _nearest(spans, a.x0, a.x1) == index == _nearest(spans, b.x0, b.x1)]
        if len(pairs) < max(2, 0.6 * len(rows)) and len(pairs) < len(rows):
            continue
        left = min(a.x0 for a, _ in pairs), max(a.x1 for a, _ in pairs)
        right = min(b.x0 for _, b in pairs), max(b.x1 for _, b in pairs)
        words = [w for line in names for w in line if start <= (w["x0"] + w["x1"]) / 2 <= end]
        parts = [[w for w in words if _nearest([left, right], w["x0"], w["x1"]) == side] for side in (0, 1)]
        if left[1] > right[0] - 0.4 * height:
            continue
        if left[1] < start:
            found.append(left)
        elif right[0] > end:
            found.append(right)
        elif all(parts) and max(w["x1"] for w in parts[0]) < min(w["x0"] for w in parts[1]):
            found.remove((start, end))
            found += [(min(w["x0"] for w in part), max(w["x1"] for w in part)) for part in parts]
    count = Counter(map(len, rows)).most_common(1)[0][0]
    return sorted(found) if count <= len(found) else None


def _ruled_rows(lines: list[list[Word]], spans: Spans, levels: list[float]) -> list[int] | None:
    """The first text line of each row, when a line is drawn under every row."""
    def middle(line: list[Word]) -> float:
        return float(sum(w["top"] + w["bottom"] for w in line) / 2 / len(line))

    bands = [[i for i, line in enumerate(lines) if above < middle(line) < below]
             for above, below in zip([0.0, *levels], levels)]
    bands = [band for band in bands if band]
    if len(bands) < 2:
        return None
    several = 0
    for band in bands:
        named, seen = 0, [0] * len(spans)
        for i in band:
            cells = _cells(lines[i], spans)
            own = [column for column, cell in enumerate(cells) if column and any(run.has_value for run in cell)]
            named += bool(cells[0] and own)
            for column in own:
                seen[column] += 1
            # The rows of a group between two lines have values in almost every line.
            several += named > 1 or len(band) > 2 and sum(times > 0.8 * len(band) for times in seen) > 1
    return [band[0] for band in bands] + [bands[-1][-1] + 1] if several <= 0.2 * len(bands) else None


def _table(lines: list[list[Word]], start: int, first: int, strokes: list[Stroke],
           before: Spans | None = None) -> dict[str, Any] | None:
    height = _height(lines[first])
    spans = before or _named_spans(lines[start:first], lines[first:first + 12])
    if spans is None:
        return None
    levels = [y for y in _levels(strokes, spans[0][0], spans[-1][1]) if y > lines[first][0]["top"]]
    last = _cells(lines[first - 1], spans) if first > start else []
    if first - start > 1 and last[0] and not any(last[1:]) and _cells(lines[first - 2], spans)[0]:
        first -= 1  # the title of the first rows
    ruled = _ruled_rows(lines[first:], spans, levels)
    starts = {first + i for i in ruled} if ruled else set()

    records: list[list[str]] = []
    values: set[int] = set()  # columns with a value in the row at hand
    usual = 0.0  # the widest space between two rows so far
    top = [cells for cells in (_cells(line, spans) for line in lines[first:first + 6])
           if any(run.has_value for cell in cells[1:] for run in cell)]
    counted = bool(top) and all(cells[0] for cells in top[:2])  # every row has a name or number of its own
    end = first
    for number in range(first, len(lines)):
        line = lines[number]
        cells = _cells(line, spans)
        gap = _gap(lines[number - 1], line)
        filled = [i for i, runs in enumerate(cells) if runs]
        own = {i for i in filled if any(run.has_value for run in cells[i])}
        texts = [" ".join(run.text for run in runs) for runs in cells]
        if number > first and _is_names(line) and _header(lines, number):
            break  # the next table
        if starts and number < max(starts):
            begins = number in starts
        else:
            across = any(sum(run.x0 < b and run.x1 > a for a, b in spans) > (1 if len(run.words) > 6 else 2)
                         for run in cells[0])
            alike = bool(cells[0]) and len(own) > 1 and len(filled) > 2  # a row, however far down
            if across or gap > 6 * height or len(records) > 1 and not alike and gap > 1.5 * usual + 0.5 * height:
                break  # text, or something else further down
            begins = len(filled) >= 2 and bool(own - {0}) and (not values or bool(own & values) or bool(cells[0]))
            begins = begins or number == first and len(filled) == 1 and not before
            if not begins and filled == [0] and number + 1 < len(lines) and gap < 2.5 * height:
                # The title of the rows below it, or the rest of a long name.
                below = _cells(lines[number + 1], spans)
                begins = bool(below[0]) and any(run.has_value for cell in below[1:] for run in cell) \
                    and _gap(line, lines[number + 1]) < 2.5 * height \
                    and (gap > 0.6 * height or not records or below[0][0].x0 > cells[0][0].x0 + 0.5 * height)
            if begins and records and counted and not cells[0]:
                break  # a total
            if not begins:
                title = len(filled) == 1 and filled[0] == 0 and gap > 0.6 * height
                # The footer starts at the side like a row, stands as far away as
                # one, and no row follows. A note between two rows is not one.
                apart = bool(cells[0]) and usual > 0.8 * height and gap > 0.9 * usual \
                    and not any(run.has_value for line in lines[number + 1:number + 3] for run in _runs(line))
                line_between = any(lines[number - 1][0]["bottom"] - 1 < y < line[0]["top"] + 1 for y in levels)
                if apart or line_between or not records and not before or number > first and gap > 2.5 * height or title or line[-1]["x1"] > spans[-1][1] + 4 * height \
                        or own & values and len(filled) > 1:
                    break
        if begins or not records:
            if records:
                usual = max(usual, gap)
            records.append(texts)
            values = own
        else:
            records[-1] = [join_lines(a, b) if a and b else a or b for a, b in zip(records[-1], texts)]
            values |= own
        end = number + 1
    if not records:
        return None
    return _as_table(lines, spans, records, start, first, end)


def _as_table(lines: list[list[Word]], spans: Spans, records: list[list[str]],
              start: int, first: int, end: int) -> dict[str, Any]:
    header: list[list[str]] = []
    if start < first:
        start, header = _names(lines, spans, start, first)
    members = [w for line in lines[start:end] for w in line]
    return {
        "bbox": (min(w["x0"] for w in members), min(w["top"] for w in members),
                 max(w["x1"] for w in members), max(w["bottom"] for w in members)),
        "starts": [x0 for x0, _ in spans],
        "spans": spans,
        "rows": [*header, *([reading_order(cell) for cell in row] for row in records)],
        "columns": len(spans),
        "header_rows": len(header),
        "words": members,
        "end": end,
    }


def _names(lines: list[list[Word]], spans: Spans, start: int, first: int) -> tuple[int, list[list[str]]]:
    """The rows of names, and the line where they start."""
    height = _height(lines[first - 1])

    def over_several(line: list[Word]) -> bool:
        return any(sum(run.x0 < (a + b) / 2 < run.x1 for a, b in spans) > 1 for run in _runs(line))

    # Names that stand over several others, each with its own columns.
    top = max((number + 1 for number in range(start, first - 1) if over_several(lines[number])), default=start)
    upper = start
    if top == start and start and _gap(lines[start - 1], lines[start]) < height:
        upper -= 1
    groups = [group for line in lines[upper:top] if (group := names_above(line, spans, 0.7 * height)) is not None]
    if len(groups) < top - upper:  # something else stands there
        upper, groups = top, []
    names = [""] * len(spans)
    for line in lines[top:first]:
        parts: dict[int, list[str]] = {}
        for run in _runs(line):
            for word in run.words:
                parts.setdefault(_nearest(spans, word["x0"], word["x1"]), []).append(word["text"])
        for i, texts in parts.items():
            names[i] = join_lines(names[i], " ".join(texts)) if names[i] else " ".join(texts)
    return upper, [*groups, [reading_order(name) for name in names]]


# ----------------------------------------------------------------------
# Labels with their values
# ----------------------------------------------------------------------

def label_lists(words: list[Word]) -> list[dict[str, Any]]:
    """Labels with a value beside each: "Invoice number   MF-20418".

    They stand alone or to the right of an address. Read line by line, the
    address would be mixed with them, and read as a table, the first pair would
    become its column names.
    """
    lines = text_lines(words)
    lists = []
    block: list[tuple[_Run, _Run, bool]] = []  # label, value and whether something stands to the left
    for line in [*lines, []]:
        pair = _pair(line) if line else None
        if pair and block and _same_list(block, pair):
            block.append(pair)
            continue
        if line and not pair and block and line[0]["x1"] < block[-1][0].x0:
            if line[-1]["x1"] < block[-1][0].x0 - _height(line):
                continue  # a line of the address between two labels
        if _is_list(block):
            members = [w for label, value, _ in block for run in (label, value) for w in run.words]
            lists.append({
                "bbox": (min(w["x0"] for w in members), min(w["top"] for w in members),
                         max(w["x1"] for w in members), max(w["bottom"] for w in members)),
                "rows": [[reading_order(label.text), reading_order(value.text)] for label, value, _ in block],
                "columns": 2,
                "words": members,
                "form": True,
            })
        block = [pair] if pair else []
    return lists


def _pair(line: list[Word]) -> tuple[_Run, _Run, bool] | None:
    """The last two texts of a line, when they can be a label and its value."""
    runs = _runs(line)
    if len(runs) < 2:
        return None
    label, value = runs[-2:]
    if label.has_value or not label.text[0].isalpha() or len(label.words) > 5 or len(value.text) > 60:
        return None
    if len(runs) > 2 and label.x0 - runs[-3].x1 < 2 * (value.x0 - label.x1):
        return None  # cells of a table
    return label, value, len(runs) > 2


def _same_list(block: list[tuple[_Run, _Run, bool]], pair: tuple[_Run, _Run, bool]) -> bool:
    above, value_above, _ = block[-1]
    label, value, _ = pair
    height = _height(label.words)
    return abs(label.x0 - above.x0) < 2 and min(abs(value.x0 - value_above.x0), abs(value.x1 - value_above.x1)) < 2 \
        and _gap(above.words, label.words) < 3 * height


def _is_list(block: list[tuple[_Run, _Run, bool]]) -> bool:
    if len(block) < 2 or all(beside for *_, beside in block):
        return False  # or the last columns of a table
    # Two columns of text look alike, but have no numbers beside short names.
    if all(label.text.endswith(":") for label, *_ in block):
        return True
    return len(block) > 2 and all(label.text[0].isupper() for label, *_ in block) \
        and any(c.isdigit() for _, value, _ in block for c in value.text)
