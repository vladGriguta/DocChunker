"""
From characters on a PDF page to paragraphs in reading order.

A PDF stores where each character is drawn, not words, lines or columns. This
module rebuilds them from positions and fonts. It knows nothing about headings
or lists: that is the parser's job.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from docchunker.processors.tables import MergedCell, has_amount, is_value
from docchunker.utils.text_utils import reading_order

_BOLD_FONT = re.compile(r"bold|black|heavy|semibd|demi", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?:;…][\"'”’»)]*$")
_HYPHENS = "-\u2010\u00ad"
_UNITS = {"m", "cm", "mm", "km", "dm", "ha", "mp"}
#: Prefixes that keep their hyphen in Romanian ("într-adevăr").
_KEEPS_HYPHEN = {"într", "dintr", "printr", "nemai", "ex", "non"}
_AND_OR = {"and", "or", "și", "sau", "ori", "und", "oder", "bzw", "et", "ou", "e", "y", "o"}

#: "IX.A.1. ", "3.2 ", "B.4 " in front of a clause.
_OUTLINE_NUMBER = re.compile(r"(?:[IVXLC]{1,6}|[A-Z]|\d{1,2})(?:\.(?:[A-Z]|\d{1,2}))+\.?\s+\S")


@dataclass
class Line:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    bold: bool
    first_word_width: float
    page: int = 0
    #: Where each word starts, with the word, to sort them into table columns.
    places: list[tuple[float, str]] = field(default_factory=list, repr=False)
    column_left: float = 0.0
    column_right: float = 0.0
    starts_bold: bool = False
    ends_bold: bool = False
    underlined: bool = False
    justified: bool = False
    #: Where the text after a label starts, as in "2019-2021    Engineer".
    label_end: float | None = None
    #: "header" or "footer" when other pages repeat it there.
    repeated: str = ""

    @property
    def is_full(self) -> bool:
        """True when nothing more fitted on this line, up to a short word."""
        return self.x1 > self.column_right - 1.5 * self.size

    @property
    def is_centred(self) -> bool:
        """Whether the line stands in the middle, away from both edges."""
        left, right = self.x0 - self.column_left, self.column_right - self.x1
        return min(left, right) > 2 * self.size and abs(left - right) < self.size


@dataclass
class Paragraph:
    lines: list[Line] = field(default_factory=list)
    text: str = ""

    @property
    def size(self) -> float:
        return body_size(self.lines)

    @property
    def bold(self) -> bool:
        return all(line.bold for line in self.lines)

    @property
    def underlined(self) -> bool:
        return all(line.underlined for line in self.lines)

    @property
    def x0(self) -> float:
        return self.lines[0].x0

    @property
    def top(self) -> float:
        return self.lines[0].top


def _weighted(lines: list[Line]) -> Counter[float]:
    counts: Counter[float] = Counter()
    for line in lines:
        counts[line.size] += len(line.text)
    return counts


def body_size(lines: list[Line], in_tables: Counter[float] | None = None) -> float:
    """The font size most of the text is set in.

    ``in_tables`` adds the letters of tables. Statements and invoices have most
    of their text there, and small print would win otherwise.
    """
    counts = _weighted(lines)
    size = counts.most_common(1)[0][0] if counts else 12.0
    if in_tables:
        counts.update(in_tables)
        often = 0.6 * max(counts.values())
        size = max([size, *(s for s in in_tables if counts[s] >= often)])
    return size


# ----------------------------------------------------------------------
# Characters and lines
# ----------------------------------------------------------------------

def without_doubles(chars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drops letters drawn twice at almost the same place to look bold.

    In small print the two letters of "office" are only a point apart, so what
    counts is how much of the letter is covered.
    """
    seen: dict[tuple[str, int, int], list[tuple[float, float]]] = {}
    kept = []
    for char in chars:
        left, top = char["x0"], char["top"]
        x, y = round(left), round(top)
        if char["text"].strip():
            near = 2.0
            if char["text"].isalnum() and char["x1"] > left:
                near = min(1.5, 0.5 * (char["x1"] - left))
            if any(abs(left - a) < near and abs(top - b) < 2
                   for dx in (0, -1, 1, -2, 2) for dy in (0, -1, 1, -2, 2)
                   for a, b in seen.get((char["text"], x + dx, y + dy), ())):
                continue
            seen.setdefault((char["text"], x, y), []).append((left, top))
        kept.append(char)
    return kept


def is_unreadable(text: str) -> bool:
    """Whether a font does not say which letter this is."""
    return text.startswith("(cid:") or text == "\ufffd" or text < " " and text not in "\t\n\r"


def mark_unreadable(chars: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Replaces what stands for unknown letters, and counts them.

    Any number of them in a row, as in "(cid:12)(cid:7)", becomes one
    replacement character. Control characters mostly stand for a space.
    """
    count, marked, in_run = 0, [], False
    for char in chars:
        if not is_unreadable(char["text"]):
            # Two Arabic letters drawn as one come in the order they are read,
            # unlike everything else on the page.
            text = char["text"]
            marked.append({**char, "text": text[::-1]} if len(text) > 1 and reading_order(text) != text else char)
            in_run = False
            continue
        count += 1
        control = char["text"][0] not in "(\ufffd"
        if control or not in_run:
            marked.append({**char, "text": " " if control else "\ufffd"})
        in_run = not control
    return marked, count


def reading_direction(chars: list[dict[str, Any]]) -> int:
    """How far most of the text on a page is turned: 0, 90, 180 or 270 degrees,
    counted against the clock. 0 unless nearly all of it runs the same way."""
    turns = Counter(_turn(char) for char in chars if char["text"].strip())
    if not turns:
        return 0
    turn, count = turns.most_common(1)[0]
    return turn if count > 0.8 * sum(turns.values()) else 0


def _turn(char: dict[str, Any]) -> int:
    a, b = (char.get("matrix") or (1, 0))[:2]
    return round(math.degrees(math.atan2(b, a)) / 90) * 90 % 360


def turned_upright(chars: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Characters written up or down the page, laid out as if they ran from left
    to right. One list for each of the two directions, without the empty ones."""
    up: list[dict[str, Any]] = []
    down: list[dict[str, Any]] = []
    for char in chars:
        x0, x1, top, bottom = char["x0"], char["x1"], char["top"], char["bottom"]
        if _turn(char) == 270:
            place, target = (top, bottom, -x1, -x0), down
        else:
            place, target = (-bottom, -top, x0, x1), up
        target.append({**char, "x0": place[0], "x1": place[1], "top": place[2], "bottom": place[3],
                       "doctop": place[2], "width": bottom - top, "height": x1 - x0, "upright": True})
    return [turned for turned in (up, down) if turned]


def split_off_slanted(chars: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """Separates text that runs at an angle, such as a watermark across the page.

    Its letters would otherwise land one by one between the lines of the page.
    They are put together in the order in which they were drawn.
    """
    straight, text, last = [], "", None
    for char in chars:
        a, b, _, _, x, y = char.get("matrix") or (1, 0, 0, 1, 0, 0)
        angle = math.degrees(math.atan2(b, a)) % 90
        if min(angle, 90 - angle) < 2:
            straight.append(char)
            continue
        if last is not None:
            before, (a0, b0, _, _, x0, y0) = last, last["matrix"]
            scale = math.hypot(a0, b0) or 1.0
            along = ((x - x0) * a0 + (y - y0) * b0) / scale - before["adv"] * scale
            across = ((y - y0) * a0 - (x - x0) * b0) / scale
            if abs(along) > 0.2 * char["size"] or abs(across) > 0.5 * char["size"]:
                text += " "
        text += char["text"]
        last = char
    return straight, " ".join(text.split())


def _rows(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Words grouped by the line they stand on, top to bottom, left to right.

    A word joins a line when most of its height is inside it. That takes in
    raised numbers and keeps small print apart from a large title below it.
    """
    rows: list[list[dict[str, Any]]] = []
    top = bottom = 0.0
    for word in sorted(words, key=lambda w: (w["top"] + w["bottom"]) / 2):
        shared = min(bottom, word["bottom"]) - max(top, word["top"])
        height = word["bottom"] - word["top"]
        if rows and shared > 0.55 * min(height, bottom - top):
            rows[-1].append(word)
            if height > bottom - top:
                top, bottom = word["top"], word["bottom"]
        else:
            rows.append([word])
            top, bottom = word["top"], word["bottom"]
    for row in rows:
        row.sort(key=lambda w: w["x0"])
    return rows


def without_line_numbers(words: list[dict[str, Any]], margins: list[float]) -> list[dict[str, Any]]:
    """Words of a page without the line numbers that contracts, court papers
    and manuscripts carry in the left margin.

    A numbered list and the first column of a table look similar. Line numbers
    stand left of everything else, are on every line without a gap in the
    count, and the lines beside them go on in the middle of a sentence.
    ``margins`` keeps where they stood, so that short pages are recognised too.
    """
    rows = _rows(words)
    numbered = [i for i, row in enumerate(rows) if re.fullmatch(r"\d{1,4}", row[0]["text"])]
    if not numbered:
        return words
    right = Counter(round(rows[i][0]["x1"]) for i in numbered).most_common(1)[0][0]
    numbered = [i for i in numbered if abs(rows[i][0]["x1"] - right) < 1.5]
    texts = {i: row[1:] if i in numbered else row for i, row in enumerate(rows)
             if numbered[0] <= i <= numbered[-1]}
    values = [int(rows[i][0]["text"]) for i in numbered]
    known = any(abs(right - margin) < 1.5 for margin in margins)
    if any(b - a != 1 for a, b in zip(values, values[1:])):
        return words
    if not known and (len(numbered) < 8 or len(numbered) < 0.9 * len(texts)):
        return words  # tables and text boxes have no numbers, but come later
    beside = [row for row in texts.values() if row]
    if not known and len(beside) < 0.4 * len(texts):
        return words  # numbers are what the page is about
    if any(row[0]["x0"] < right + 0.4 * (row[0]["bottom"] - row[0]["top"]) for row in beside):
        return words
    if not known and sum(row[0]["text"][0].islower() for row in beside) < 0.25 * len(beside):
        return words
    if not known:
        margins.append(right)
    numbers = {id(rows[i][0]) for i in numbered}
    return [word for word in words if id(word) not in numbers]


def is_running_text(table: Any, words: list[dict[str, Any]]) -> bool:
    """Whether what looks like the cells of a drawn table are the backgrounds
    of highlighted words, or frames that happen to lie on a text.

    The text runs on across their edges then, with no more than a space, or
    the edge even cuts a word. Between two cells there is more room.
    """
    across = apart = 0
    for row in table.rows:
        cells = [cell for cell in row.cells if cell]
        for cell, following in zip(cells, cells[1:]):
            edge = (cell[2] + following[0]) / 2
            inside = [w for w in words if row.bbox[1] <= (w["top"] + w["bottom"]) / 2 <= row.bbox[3]
                      and w["x1"] > cell[0] and w["x0"] < following[2]]
            for line in _rows(inside):
                cut = next((w for w in line if w["x0"] + 1.5 < edge < w["x1"] - 1.5), None)
                if cut is not None:
                    # A single word can also be too long for its cell.
                    across += cut is not line[0] or cut["x0"] - cell[0] > 12
                    continue
                left = [w for w in line if w["x1"] <= edge + 1.5]
                right = [w for w in line if w["x0"] >= edge - 1.5]
                if left and right:
                    space = right[0]["x0"] - left[-1]["x1"]
                    if space < 0.35 * (left[-1]["bottom"] - left[-1]["top"]):
                        across += 1
                    else:
                        apart += 1
    return across > apart


def _is_justified(row: list[dict[str, Any]]) -> bool:
    """Whether a line of text was stretched to the right edge, with wide spaces.

    All of them are equally wide then. The cells of a table are not that
    regular, except for columns of numbers.
    """
    if len(row) < 4:
        return False
    gaps = [b["x0"] - a["x1"] for a, b in zip(row, row[1:])]
    words = sum(any(c.islower() for c in w["text"]) for w in row)
    height = row[0]["bottom"] - row[0]["top"]
    if max(gaps) > 3 * height and max(gaps) - min(gaps) > 1:
        return False  # names of columns that happen to be about equally long
    return min(gaps) > 0.4 * height and max(gaps) - min(gaps) < 0.1 * max(gaps) + 0.3 and words >= 0.5 * len(row)


def _label_end(row: list[dict[str, Any]], size: float) -> float | None:
    """Where the text after a short label and a wide space starts."""
    if _is_justified(row):
        return None
    gaps = [b["x0"] - a["x1"] for a, b in zip(row, row[1:])]
    for index, gap in enumerate(gaps[:4]):
        others = gaps[:index] + gaps[index + 1:]
        if gap > 0.7 * size and (not others or gap > 1.8 * max(others)):
            if any(c.isalnum() for w in row[:index + 1] for c in w["text"]):
                return float(row[index + 1]["x0"])
    return None


def _word_text(word: dict[str, Any], size: float, baseline: float) -> str:
    """Text of a word. A raised small number is a note mark: "law1" -> "law[1]"."""
    text, raised = "", ""
    for char in word["chars"]:
        small = char["size"] < 0.8 * size and baseline - char["bottom"] > 0.12 * size
        if small and char["text"].isdigit():
            raised += char["text"]
            continue
        text += char["text"]
    if not raised:
        return str(word["text"])
    letters = re.sub(r"\W", "", text)
    if len(letters) == 1 or letters.lower() in _UNITS:  # x2, 25 m2
        return str(word["text"])
    return f"{text}[{raised}]"


def _make_line(row: list[dict[str, Any]], page: int) -> Line:
    chars = [c for word in row for c in word["chars"] if c["text"].strip()]
    sizes = Counter(round(c["size"] * 2) / 2 for c in chars)
    size = sizes.most_common(1)[0][0] if sizes else 12.0
    baseline = max((c["bottom"] for c in chars if abs(c["size"] - size) < 0.6), default=row[0]["bottom"])
    bold = sum(1 for c in chars if _BOLD_FONT.search(c["fontname"]))
    return Line(
        text=reading_order(" ".join(_word_text(word, size, baseline) for word in row)),
        x0=row[0]["x0"],
        x1=max(word["x1"] for word in row),
        top=min(word["top"] for word in row),
        bottom=max(word["bottom"] for word in row),
        size=size,
        bold=bool(chars) and bold >= 0.8 * len(chars),
        starts_bold=bool(chars and _BOLD_FONT.search(chars[0]["fontname"])),
        ends_bold=bool(chars and _BOLD_FONT.search(chars[-1]["fontname"])),
        label_end=_label_end(row, size),
        first_word_width=row[0]["x1"] - row[0]["x0"],
        places=[(word["x0"], word["text"]) for word in row],
        page=page,
    )


# ----------------------------------------------------------------------
# Columns
# ----------------------------------------------------------------------

def _longest_support(rows: list[list[dict[str, Any]]], x: float, open_at: set[int]) -> int:
    """How many lines leave x open, in the longest stretch no line runs across."""
    best = count = 0
    for index, row in enumerate(rows):
        if any(w["x0"] < x < w["x1"] for w in row) or \
                index not in open_at and row[0]["x0"] < x < row[-1]["x1"]:
            count = 0
        elif index in open_at:
            count += 1
            best = max(best, count)
    return best


def _are_labels(rows: list[list[dict[str, Any]]], gutter: float) -> bool:
    """Whether a narrow left side holds dates or labels for the text beside it.

    Running text breaks anywhere, so many of its lines start with a small
    letter. Labels hardly ever do.
    """
    lines = [[w for w in row if w["x1"] < gutter] for row in rows
             if not any(w["x0"] < gutter < w["x1"] for w in row)]
    starts = [line[0]["text"][:1] for line in lines if line]
    return sum(c.islower() for c in starts) < 0.15 * len(starts)


def _is_own_column(rows: list[list[dict[str, Any]]], gutter: float) -> bool:
    """Whether the lines on the left are spaced on their own, not set beside
    lines on the right as labels are."""
    words = [w for row in rows for w in row]
    texts = [[w for w in row if w["x1"] < gutter] for row in rows]
    several = [sum(any(c.isalpha() for c in w["text"]) for w in line) > 1 for line in texts if line]
    if sum(several) < 0.5 * len(several):
        return False  # numbers, or labels of one word
    rights = [w["bottom"] for w in words if w["x0"] > gutter]
    lefts = {round(w["bottom"], 1): w for w in words if w["x1"] < gutter}
    if len(lefts) < 3 or not rights:
        return False
    beside = [w for w in lefts.values() if min(rights) - 2 < w["bottom"] < max(rights) + 2]
    offsets = [min((bottom - w["bottom"] for bottom in rights), key=abs) for w in beside]
    heights = [w["bottom"] - w["top"] for w in beside]
    return len(offsets) >= 3 and max(offsets) - min(offsets) > 0.35 * max(heights)


def _find_gutter(rows: list[list[dict[str, Any]]]) -> float | None:
    """The x position between two text columns, or None.

    A gutter is an empty strip at the same place on many lines, with real text
    on both sides: each side is wide and its lines mostly fill it. That keeps
    list markers, forms and tables without borders in one piece.

    The lines have to follow each other: a few titles with a date in front,
    spread over a page of ordinary text, do not make two columns.
    """
    left = min(w["x0"] for row in rows for w in row)
    right = max(w["x1"] for row in rows for w in row)
    width = right - left
    gaps: list[tuple[float, float, int]] = []
    for index, row in enumerate(rows):
        if _is_justified(row):
            continue
        for a, b in zip(row, row[1:]):
            if b["x0"] - a["x1"] >= max(8.0, 0.8 * (a["bottom"] - a["top"])):
                gaps.append((a["x1"], b["x0"], index))
    best: tuple[int, float] | None = None
    for x in {round((a + b) / 2) for a, b, _ in gaps}:
        if not left + 0.2 * width < x < right - 0.2 * width:
            continue
        support = _longest_support(rows, x, {i for a, b, i in gaps if a + 2 < x < b - 2})
        if support >= 3 and (best is None or support > best[0]):
            best = (support, float(x))
    if best is None:
        return None
    gutter = best[1]
    lefts, rights = [], []
    for row in rows:
        before = [w for w in row if w["x1"] < gutter]
        after = [w for w in row if w["x0"] > gutter]
        if len(before) + len(after) != len(row):
            continue  # a title across both columns
        if before:
            lefts.append(before[-1]["x1"] - before[0]["x0"])
        if after:
            rights.append(after[-1]["x1"] - after[0]["x0"])
    own = gutter < left + 0.4 * width and _is_own_column(rows, gutter)
    if gutter < left + 0.4 * width and not own and _are_labels(rows, gutter):
        return None
    for widths, side in ((lefts, [[w for w in row if w["x1"] < gutter] for row in rows]),
                         (rights, [[w for w in row if w["x0"] > gutter] for row in rows])):
        if not widths or max(widths) < (0.1 if own else 0.2) * width:
            return None
        # Two of three columns on one side: where their lines stand at different
        # heights, a line fills no more than one of them.
        if sorted(widths)[len(widths) // 2] < 0.6 * max(widths) and _find_gutter([row for row in side if row]) is None:
            return None
    return gutter


def mark_underlined(lines: list[Line], strokes: list[dict[str, Any]]) -> None:
    """Notes which lines are underlined from end to end. Links do not count."""
    flat = [s for s in strokes if s["bottom"] - s["top"] < 2 and s["x1"] - s["x0"] > 2]
    for line in lines:
        if re.search(r"://|www\.|@", line.text):
            continue
        under = [s for s in flat if line.bottom - 0.35 * line.size < s["top"] < line.bottom + 0.15 * line.size
                 and s["x0"] > line.x0 - 2 and s["x1"] < line.x1 + 2]
        line.underlined = sum(s["x1"] - s["x0"] for s in under) > 0.85 * (line.x1 - line.x0)


def rarely_hyphenates(lines: list[Line]) -> bool:
    """Whether words were probably not broken at the end of lines.

    A program that breaks words does so on many lines. When only one or two
    lines of a longer text end in a hyphen, the hyphen belongs to the word.
    """
    full = [line for line in lines if line.is_full]
    broken = [re.search(rf"([^\W\d_]+)[{_HYPHENS}]$", line.text) for line in full]
    ends = sum(match is not None and not match.group(1).isupper() for match in broken)
    return len(full) >= 25 and ends < 0.05 * len(full)


def _regions_by_part(rows: list[list[dict[str, Any]]]) -> list[list[dict[str, Any]]]:
    """Regions of a page of which only a part has columns, such as its footer.

    The parts are what wide empty strips across the page separate. Nothing is
    returned when none of them has columns.
    """
    parts = [[rows[0]]]
    for above, row in zip(rows, rows[1:]):
        height = max(w["bottom"] - w["top"] for w in row)
        apart = min(w["top"] for w in row) - max(w["bottom"] for w in above) > 2.5 * height
        if apart:
            parts.append([row])
        else:
            parts[-1].append(row)

    def has_columns(part: list[list[dict[str, Any]]]) -> bool:
        gutter = _find_gutter(part) if len(part) >= 5 else None
        if gutter is None:
            return False
        left = [sum(w["x1"] < gutter for w in row) for row in part]
        right = [sum(w["x0"] > gutter for w in row) for row in part]
        # Running text on both sides, not a list of codes.
        return all(sum(side) >= 2.5 * sum(map(bool, side)) for side in (left, right))

    if len(parts) < 2 or not any(map(has_columns, parts)):
        return []
    regions = []
    for part in parts:
        members = [w for row in part for w in row]
        regions += reading_regions(members) if has_columns(part) else [members]
    return regions


def reading_regions(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Words split into regions that are read one after the other."""
    if not words:
        return []
    rows = _rows(words)
    gutter = _find_gutter(rows) if len(rows) >= 3 else None
    if gutter is None:
        return _regions_by_part(rows) or [words]
    regions: list[list[dict[str, Any]]] = []
    left: list[dict[str, Any]] = []
    right: list[dict[str, Any]] = []
    across: list[dict[str, Any]] = []

    def close_columns() -> None:
        nonlocal left, right
        regions.extend(reading_regions(left) + reading_regions(right))
        left, right = [], []

    for row in rows:
        if any(w["x0"] < gutter < w["x1"] for w in row):
            close_columns()
            across.extend(row)
            continue
        if across:
            regions.append(across)
            across = []
        left += [w for w in row if w["x1"] <= gutter]
        right += [w for w in row if w["x0"] >= gutter]
    close_columns()
    if across:
        regions.append(across)
    return regions


# ----------------------------------------------------------------------
# Tables with lines between the rows only
# ----------------------------------------------------------------------

@dataclass
class _Rule:
    """A line across a table, drawn cell by cell: where it is and is cut."""
    y: float
    edges: list[float]


def _underlines(stroke: dict[str, Any], words: list[dict[str, Any]]) -> bool:
    """Whether a line belongs to the text on it: right below, and as long."""
    on_it = [w for w in words if w["x0"] > stroke["x0"] - 2 and w["x1"] < stroke["x1"] + 2 and
             -0.35 < (stroke["top"] - w["bottom"]) / max(w["bottom"] - w["top"], 1) < 0.2]
    return bool(on_it) and max(w["x1"] for w in on_it) - min(w["x0"] for w in on_it) \
        > 0.85 * (stroke["x1"] - stroke["x0"])


def _rules(strokes: list[dict[str, Any]], words: list[dict[str, Any]]) -> list[_Rule]:
    """Horizontal lines made of pieces that touch each other, top to bottom."""
    flat = [s for s in strokes if s["bottom"] - s["top"] < 2 and s["x1"] - s["x0"] > 4]
    if len(flat) > 5000:
        return []  # a map or a technical drawing
    flat = sorted((s for s in flat if not _underlines(s, words)), key=lambda s: s["top"])
    levels: list[list[dict[str, Any]]] = []
    for stroke in flat:
        if levels and stroke["top"] - levels[-1][0]["top"] < 1.5:
            levels[-1].append(stroke)
        else:
            levels.append([stroke])
    rules = []
    for level in levels:
        edges: list[float] = []
        for stroke in sorted(level, key=lambda s: (s["x0"], s["x1"])):
            if edges and abs(stroke["x0"] - edges[-1]) < 1.5:
                edges.append(stroke["x1"])
            elif not edges or stroke["x0"] > edges[-1]:
                if edges:
                    rules.append(_Rule(level[0]["top"], edges))
                edges = [stroke["x0"], stroke["x1"]]
        rules.append(_Rule(level[0]["top"], edges))
    return rules


def _same_edges(a: list[float], b: list[float]) -> bool:
    return len(a) == len(b) and all(abs(x - y) < 2 for x, y in zip(a, b))


def _crosses(words: list[dict[str, Any]], edges: list[float]) -> bool:
    return any(w["x0"] < edge - 1 and w["x1"] > edge + 1 for w in words for edge in edges[1:-1])


def _row_beyond(words: list[dict[str, Any]], edges: list[float], y: float, reach: float,
                up: bool) -> list[dict[str, Any]]:
    """Words of the first or last row, which has no line on its far side."""
    near = [w for w in words if (y - reach < w["top"] and w["bottom"] < y + 1.5 if up
                                 else y - 0.5 < w["top"] and w["bottom"] < y + reach)]
    lines = _rows(near)
    if up:
        lines.reverse()
    found: list[list[dict[str, Any]]] = []
    for line in lines:
        if found:
            above, below = (line, found[-1]) if up else (found[-1], line)
            gap = min(w["top"] for w in below) - max(w["bottom"] for w in above)
            if gap > 0.8 * (line[0]["bottom"] - line[0]["top"]):
                break
        if _crosses(line, edges):
            break
        found.append(line)
    columns = list(zip(edges, edges[1:]))
    members = [w for line in found for w in line]
    filled = sum(any(a <= (w["x0"] + w["x1"]) / 2 < b for w in members) for a, b in columns)
    return members if filled >= 2 else []


def ruled_tables(words: list[dict[str, Any]], strokes: list[dict[str, Any]],
                 names: list[list[float]]) -> list[dict[str, Any]]:
    """Tables with a line under each row and none between the columns.

    Web pages printed to PDF look like this: invoices, statements, reports. The
    line is drawn for each cell, so its pieces show where the columns are.
    ``names`` holds what is known about rows of column names with a frame or a
    background: their top, their bottom and the edges of their cells.
    """
    groups: list[list[_Rule]] = []
    for rule in _rules(strokes, words):
        for group in groups:
            if _same_edges(group[-1].edges, rule.edges):
                group.append(rule)
                break
        else:
            groups.append([rule])

    tables = []
    for group in groups:
        edges = group[0].edges
        if len(edges) < 3 or len(group) < 2:
            continue
        inside = [w for w in words if edges[0] - 2 < w["x0"] and w["x1"] < edges[-1] + 2]
        head = next(([y0, y1] for y0, y1, *cells in names
                     if _same_edges(cells, edges) and -2 < group[0].y - y1 < 120), None)
        levels = [rule.y for rule in group]
        if head is not None and levels[0] - head[1] > 3:
            levels.insert(0, head[1])
        bands = []
        for top, bottom in zip(levels, levels[1:]):
            if bottom - top > 3:
                bands.append([w for w in inside if top - 1 <= (w["top"] + w["bottom"]) / 2 < bottom + 1])
        # Text across the columns, or none at all, is not a row: another table
        # with the same columns may start below it.
        if any(not band or _crosses(band, edges) for band in bands):
            continue
        members = {id(w) for w in inside}
        if any(id(w) not in members and levels[0] < (w["top"] + w["bottom"]) / 2 < levels[-1]
               and w["x0"] < edges[-1] - 2 and w["x1"] > edges[0] + 2 for w in words):
            continue  # text sticks out of it
        reach = 1.3 * sorted(b - a for a, b in zip(levels, levels[1:]))[(len(levels) - 1) // 2]
        first = [] if head else _row_beyond(inside, edges, levels[0], reach, up=True)
        last = _row_beyond(inside, edges, levels[-1], reach, up=False)
        bands = [band for band in (first, *bands, last) if band]
        columns, shared = _shared_columns(
            [row for band in bands for row in _rows(band)], list(zip(edges, edges[1:])),
            max((w["bottom"] - w["top"] for band in bands for w in band), default=0.0))
        rows = []
        for band in bands:
            row = [""] * len(columns)
            for line in _cells(_rows(band), columns, shared):
                row = _join_cells(row, line, _rows(band), columns)
            rows.append(row)
        if len(rows) < 2 or sum(sum(map(bool, row)) > 1 for row in rows) < 0.7 * len(rows):
            continue
        found = [w for band in bands for w in band]
        if sum(w["text"].strip(".…·") == "" for w in found) > 0.3 * len(found):
            continue  # a table of contents, with dots up to the page number
        tables.append({
            "bbox": (edges[0], min(w["top"] for w in found), edges[-1], max(w["bottom"] for w in found)),
            "rows": rows,
            "columns": len(columns),
            "words": found,
            "names": head,
        })
    return tables


# ----------------------------------------------------------------------
# Tables without lines
# ----------------------------------------------------------------------

def _intervals(rows: list[list[dict[str, Any]]], gutter: float) -> list[tuple[float, float]]:
    """Horizontal stretches with text, separated by empty strips."""
    spans = sorted((w["x0"], w["x1"]) for row in rows for w in row)
    merged: list[tuple[float, float]] = []
    for x0, x1 in spans:
        if merged and x0 - merged[-1][1] < gutter:
            merged[-1] = (merged[-1][0], max(merged[-1][1], x1))
        else:
            merged.append((x0, x1))
    return merged


def _bands(rows: list[list[dict[str, Any]]]) -> list[list[list[dict[str, Any]]]]:
    """Rows of text grouped where the page has a wider empty strip across."""
    gaps = [max(0.0, min(w["top"] for w in b) - max(w["bottom"] for w in a)) for a, b in zip(rows, rows[1:])]
    height = sorted(w["bottom"] - w["top"] for row in rows for w in row)[sum(map(len, rows)) // 2]
    usual = sorted(gaps)[len(gaps) // 2] if gaps else 0.0
    bands = [[rows[0]]]
    for gap, row in zip(gaps, rows[1:]):
        if gap > max(1.6 * usual, usual + 0.3 * height):
            bands.append([row])
        else:
            bands[-1].append(row)
    return bands


def _cells(rows: list[list[dict[str, Any]]], columns: list[tuple[float, float]],
           groups: tuple[range, ...] = ()) -> list[list[str]]:
    """Text of every column on every line. The columns of a group can have a
    name in common."""
    lines = []
    for row in rows:
        cells = [""] * len(columns)
        for word in row:
            middle = (word["x0"] + word["x1"]) / 2
            index = min(range(len(columns)), key=lambda i: max(columns[i][0] - middle, middle - columns[i][1], 0))
            cells[index] = f"{cells[index]} {word['text']}".strip()
        cells = [reading_order(cell) for cell in cells]
        for group in groups:
            _spread_names(row, cells, columns, group)
        lines.append(cells)
    return lines


def _shared_columns(rows: list[list[dict[str, Any]]], columns: list[tuple[float, float]],
                    height: float) -> tuple[list[tuple[float, float]], tuple[range, ...]]:
    """The columns, with those taken apart that hold several values side by side.

    A name such as "All items" above "Number" and "Percent" closes the empty
    strip between the two. The numbers below still stand apart, on every line.
    A number written with spaces, "1 022 490", has narrow ones. Also returns
    which columns were one.
    """
    found: list[tuple[float, float]] = []
    groups = []
    for start, end in columns:
        lines = [[w for w in row if start <= (w["x0"] + w["x1"]) / 2 <= end] for row in rows]
        values = [line for line in lines if line and all(is_value(w["text"]) for w in line)]
        count = Counter(map(len, values)).most_common(1)[0][0] if values else 1
        alike = [line for line in values if len(line) == count]
        apart = min((b["x0"] - a["x1"] for line in alike for a, b in zip(line, line[1:])), default=0.0)
        ends = [max(w["x1"] for w in place) for place in zip(*alike)]
        starts = [min(w["x0"] for w in place) for place in zip(*alike)]
        if count < 2 or len(alike) < max(3, 0.8 * len(values)) or apart < 0.45 * height \
                or any(b - a < 1 for a, b in zip(ends, starts[1:])):
            found.append((start, end))
        else:
            edges = [start, *((a + b) / 2 for a, b in zip(ends, starts[1:])), end]
            groups.append(range(len(found), len(found) + count))
            found += zip(edges, edges[1:])
    return found, tuple(groups)


def _spread_names(row: list[dict[str, Any]], cells: list[str], columns: list[tuple[float, float]],
                  group: range) -> None:
    """Puts a name that stands above several of the columns of a group over
    each of them, as a merged cell."""
    start, end = columns[group[0]][0], columns[group[-1]][1]
    words = [w for w in row if start <= (w["x0"] + w["x1"]) / 2 <= end]
    if not words or all(is_value(w["text"]) for w in words):
        return
    height = max(w["bottom"] - w["top"] for w in words)
    runs = [[words[0]]]
    for word in words[1:]:
        if word["x0"] - runs[-1][-1]["x1"] < 0.45 * height:
            runs[-1].append(word)
        else:
            runs.append([word])
    texts: dict[int, list[str]] = {}
    merged: dict[int, str] = {}
    place = {id(w): sum(w["x0"] + w["x1"] > 2 * columns[i][1] for i in group[:-1]) + group[0] for w in words}
    for run in runs:
        # "method method" or "$10,000 $15,000": names that stand close together.
        if any(place[id(a)] != place[id(b)] and (a["text"] == b["text"] or all(re.search(r"\d", w["text"]) for w in (a, b)))
               for a, b in zip(run, run[1:])):
            for word in run:
                texts.setdefault(place[id(word)], []).append(word["text"])
            continue
        left, right = run[0]["x0"], run[-1]["x1"]
        text = reading_order(" ".join(w["text"] for w in run))
        over = [i for i in group if left < columns[i][1] - 1 and right > columns[i][0] + 1]
        if len(runs) == 1 and abs(left + right - start - end) < 0.2 * (end - start):
            over = list(group)  # one short name in the middle
        texts.setdefault(over[0], []).append(text)
        merged.update((i, text) for i in over[1:])
    for i in group:
        cells[i] = " ".join(texts[i]) if i in texts else MergedCell(merged[i]) if i in merged else ""


def _join_cells(above: list[str], below: list[str], band: list[list[dict[str, Any]]],
                columns: list[tuple[float, float]]) -> list[str]:
    """Two text lines of one table row, joined cell by cell."""
    joined = []
    for index, (a, b) in enumerate(zip(above, below)):
        if a and b:
            start, end = columns[index]
            limit = columns[index + 1][0] if index + 1 < len(columns) else end
            own = [w for row in band for w in row if start <= (w["x0"] + w["x1"]) / 2 <= end]
            spare = limit - max((w["x1"] for w in own), default=start)
            digit = max((c["x1"] - c["x0"] for w in own for c in w["chars"] if c["text"].isdigit()), default=0)
            joined.append(join_in_cell(a, b, spare, digit))
        else:
            joined.append(a or b)
    return joined


def _band_rows(band: list[list[dict[str, Any]]], columns: list[tuple[float, float]],
               groups: tuple[range, ...] = ()) -> list[list[str]]:
    """The table rows in a group of text lines.

    Either every line with something in the first column starts a row, or the
    whole group is one row whose cells run over several lines.
    """
    lines = _cells(band, columns, groups)
    starts = [bool(cells[0]) for cells in lines]
    shared = sum(sum(map(bool, cells)) > 1 for cells in lines)
    restarts = sum(not a and b for a, b in zip(starts, starts[1:]))
    below = sum(any(cells[1:]) for cells in lines)  # not only the name of a group
    amounts = [i for i, column in enumerate(zip(*lines)) if i and sum(map(bool, column)) >= max(2, 0.8 * below)
               and all(is_value(cell) for cell in column if cell)]
    if len(lines) < 3 or not (restarts or all(starts) and shared >= 0.8 * len(lines)):
        # Two columns with an amount on nearly every line, as in accounts: no
        # cell goes on on the next line. Otherwise all is one row.
        starts = [True] + [len(amounts) > 1 and any(cells[i] for i in amounts) for cells in lines[1:]]
    else:
        # Lines inside a cell stand closer together than two rows.
        gaps = [min(w["top"] for w in b) - max(w["bottom"] for w in a) for a, b in zip(band, band[1:])]
        between = sorted(gap for gap, start in zip(gaps, starts[1:]) if start)
        usual = between[len(between) // 2] if between else 0.0
        # As far down as the next row, a line without a first cell is a row too:
        # the first cell covers several rows, or the name is not repeated.
        far = sum(starts) > 2 and usual > 0.6 * (band[0][0]["bottom"] - band[0][0]["top"])
        starts = [True] + [
            start and gap > 0.6 * usual - 0.5 or far and gap > 0.8 * usual and sum(map(bool, cells)) > 1
            for start, gap, cells in zip(starts[1:], gaps, lines[1:])]

    rows: list[list[str]] = []
    for start, line in zip(starts, lines):
        if start:
            rows.append(line)
        else:
            rows[-1] = _join_cells(rows[-1], line, band, columns)
    return rows


def _form_beside_text(rows: list[list[dict[str, Any]]], gutter: float) -> dict[str, Any] | None:
    """Labels with their values, to the right of text they do not belong to.

    An address on the left and "IBAN", "Currency" on the right are not three
    columns of a table. Lines that have only one of the two sides, or do not
    stand at the same height, give them away, while every line on the right has
    both a label and a value.
    """
    columns = _intervals(rows, gutter)
    if len(columns) != 3:
        return None
    lines = _cells(rows, columns)
    form = [i for i, cells in enumerate(lines) if cells[1] or cells[2]]
    if len(form) < 4 or not all(lines[i][1] and lines[i][2] for i in form):
        return None
    only_text = sum(bool(cells[0]) and not cells[1] for cells in lines)
    only_form = sum(not cells[0] for cells in lines)
    if only_form < 2 or sum(bool(cells[0]) for cells in lines) < 2:
        return None
    steps = [row[0]["bottom"] - row[-1]["bottom"] for row, cells in zip(rows, lines) if cells[0] and cells[2]]
    height = rows[0][0]["bottom"] - rows[0][0]["top"]
    if only_text < 1 and (not steps or max(steps) - min(steps) < 0.2 * height):
        return None
    if columns[1][0] - columns[0][1] < 2 * (columns[2][0] - columns[1][1]):
        return None
    members = [w for row in rows for w in row if w["x0"] >= columns[1][0]]
    return {
        "bbox": (columns[1][0], min(w["top"] for w in members), columns[2][1], max(w["bottom"] for w in members)),
        "starts": [columns[1][0], columns[2][0]],
        "rows": [lines[i][1:] for i in form],
        "columns": 2,
        "words": members,
        "form": True,
    }


def _names_above(row: list[dict[str, Any]], columns: list[tuple[float, float]], gutter: float) -> list[str] | None:
    """The cells of a line right above a table with names that stand over two
    or more of its columns each, or None when the line is something else."""
    spans = _intervals([row], gutter)
    if len(spans) < 2 or all(is_value(w["text"]) for w in row):
        return None
    cells = [""] * len(columns)
    for left, right in spans:
        over = [i for i, (start, end) in enumerate(columns) if left < (start + end) / 2 < right]
        middle = (left + right) / 2
        # A short name covers the two columns on both sides of it.
        if len(over) < 2:
            over = sorted(sorted(range(len(columns)), key=lambda i: abs(sum(columns[i]) / 2 - middle))[:2])
        if len(over) < 2 or over[-1] - over[0] != len(over) - 1 or any(cells[i] for i in over):
            return None
        if abs(columns[over[0]][0] + columns[over[-1]][1] - left - right) > 0.3 * (columns[over[-1]][1] - columns[over[0]][0]):
            return None  # not in the middle above them
        words = [w for w in row if left <= w["x0"] < right]
        text = reading_order(" ".join(w["text"] for w in words))
        # Unless each word is the first line of the name of its own column.
        own = len(words) == len(over) and all(
            abs(w["x0"] + w["x1"] - sum(columns[i])) < 0.3 * (columns[i][1] - columns[i][0]) for w, i in zip(words, over))
        for place, i in enumerate(over):
            cells[i] = words[place]["text"] if own else MergedCell(text) if place else text
    # Over many columns, how far each name reaches cannot be told.
    return cells if sum(map(bool, cells)) >= 0.5 * (len(columns) - 1) else None


def open_tables(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tables that are laid out with white space only.

    Three columns of running text look similar. What sets a table apart is that
    its cells start at the same height, row after row, or that some columns
    hold no more than a code or a number.
    """
    if len(words) < 6:
        return []
    rows = _rows(words)
    height = sorted(w["bottom"] - w["top"] for w in words)[len(words) // 2]
    gutter = max(6.0, 0.6 * height)

    # Blocks of rows between which at least two empty strips stay open.
    blocks: list[list[list[dict[str, Any]]]] = []
    count = 0
    for row, following in zip(rows, [*rows[1:], []]):
        alone = 1 if _is_justified(row) else len(_intervals([row], gutter))
        if count and not _is_justified(row):
            together = len(_intervals([*blocks[-1], row], gutter))
            # One text far below the columns, or closer and over the edge of two
            # of them, is the title of something else.
            below = min(w["top"] for w in row) - max(w["bottom"] for w in blocks[-1][-1])
            beyond = row[0]["x0"] > min(w["x0"] for above in blocks[-1] for w in above) + gutter
            beside = any(w["top"] < row[0]["bottom"] - 0.5 * height for w in following)  # a cell set a little lower
            title = alone == 1 and not beside and (below > 5 * height or below > 2 * height and together < count and beyond)
            if together >= max(3, 0.7 * count) and not title:
                blocks[-1].append(row)
                count = together
                continue
        count = alone if alone >= 3 else 0
        if count:
            blocks.append([row])

    tables = []
    for block in blocks:
        run = _bands(block)
        while len(run) > 1 and len(_intervals(run[-1], gutter)) == 1:
            run.pop()  # a line of text right under the table
        lines_of_run = [row for band in run for row in band]
        columns = _intervals(lines_of_run, gutter)
        form = _form_beside_text(lines_of_run, gutter)
        if form is not None:
            tables.append(form)
            continue
        texts = [row for band in run for row in _band_rows(band, columns)]
        compact = len(texts) > len(run)
        filled = [sum(map(bool, cells)) for cells in texts]
        if sum(count > 1 for count in filled) < 0.7 * len(texts):
            continue
        if compact:
            average = [sum(len(cells[i]) for cells in texts) / len(texts) for i in range(len(columns))]
            is_table = len(texts) >= 3 and min(average) <= 12
        else:
            # One row is mostly a stretched line or the labels of a chart, unless
            # each cell holds a name with its amount.
            is_table = len(texts) >= 2 or all(has_amount(cell) for cell in texts[0] if cell)
        if is_table:
            columns, groups = _shared_columns(lines_of_run, columns, height)
            if groups:
                texts = [row for band in run for row in _band_rows(band, columns, groups)]
            first = next(i for i, row in enumerate(rows) if row is lines_of_run[0])
            above = rows[first - 1] if first and not any(rows[first - 1] is row for b in blocks for row in b) else []
            if above and min(w["top"] for w in lines_of_run[0]) - max(w["bottom"] for w in above) < height:
                upper = _names_above(above, columns, gutter)
                if upper is not None:
                    texts.insert(0, upper)
                    lines_of_run.insert(0, above)
            members = [w for row in lines_of_run for w in row]
            tables.append({
                "bbox": (columns[0][0], min(w["top"] for w in members),
                         columns[-1][1], max(w["bottom"] for w in members)),
                "starts": [start for start, _ in columns],
                "rows": texts,
                "columns": len(columns),
                "words": members,
            })
    return tables


#: "Name :" or "House No:" in front of its value.
_LABEL = re.compile(r"(?:^|\s{2}|(?<=\s))([^\W\d][^:|]{0,25}?)\s?:")


def _form_lines(lines: list[Line]) -> list[str]:
    """Texts of the lines, with a label on two close lines ("Father's / Name:")
    put together."""
    steps = sorted(b.top - a.top for a, b in zip(lines, lines[1:]))
    usual = steps[len(steps) // 2] if steps else 0.0
    texts: list[str] = []
    for above, line in zip([None, *lines], lines):
        if above is not None and ":" not in above.text and ":" in line.text and line.top - above.top < 0.75 * usual:
            texts[-1] += " " + line.text
        else:
            texts.append(line.text)
    return texts


def cards(words: list[dict[str, Any]], rects: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Boxes of one size beside and below each other, each with the same form.

    Voter lists, labels and staff lists look like this. Read as a table, one
    row would mix the lines of all cards beside each other. What tells them
    from the cells of a table is that the labels are repeated in every box.
    """
    sizes: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for rect in rects:
        width, height = rect["x1"] - rect["x0"], rect["bottom"] - rect["top"]
        if width > 80 and height > 30:
            sizes.setdefault((round(width / 2), round(height / 2)), []).append(rect)
    for boxes in sorted(sizes.values(), key=len, reverse=True):
        places = {(round(b["top"] / 3), round(b["x0"] / 3)): b for b in boxes}
        if len(places) < 4 or len({x for _, x in places}) < 2 or len({y for y, _ in places}) < 2:
            continue
        rows, members = [], []
        labels: Counter[str] = Counter()
        for _, box in sorted(places.items()):
            inside = [w for w in words if box["x0"] <= (w["x0"] + w["x1"]) / 2 <= box["x1"]
                      and box["top"] <= (w["top"] + w["bottom"]) / 2 <= box["bottom"]]
            if inside:
                lines = _form_lines(region_lines(inside, 0))
                rows.append(lines)
                members += inside
                labels.update({label for line in lines for label in _LABEL.findall(line)})
        shared = sum(count >= 0.8 * len(rows) for count in labels.values())
        if len(rows) < 4 or shared < 2 or len({id(w) for w in members}) < len(members):
            continue
        return {"bbox": (min(b["x0"] for b in boxes), min(b["top"] for b in boxes),
                         max(b["x1"] for b in boxes), max(b["bottom"] for b in boxes)),
                "rows": rows, "columns": max(map(len, rows)), "words": members}
    return None


def rest_of_row(lines: list[Line], starts: list[float]) -> list[str] | None:
    """The rest of a table row that a page break cut, by column.

    None when the lines are something else: then they start in the first column,
    or at places where no column starts.
    """
    cells = [""] * len(starts)
    for line in sorted(lines, key=lambda line: (round(line.top), line.x0)):
        parts: dict[int, list[str]] = {}
        for x, text in line.places:
            column = max((i for i, start in enumerate(starts) if start <= x + 3), default=0)
            if column == 0 or column not in parts and x > starts[column] + 3:
                return None
            parts.setdefault(column, []).append(text)
        for column, words in parts.items():
            text = reading_order(" ".join(words))
            cells[column] = join_lines(cells[column], text) if cells[column] else text
    return cells


def backgrounds(rects: list[dict[str, Any]], lines: list[dict[str, Any]]) -> set[tuple[float, ...]]:
    """The boxes that only colour the lines of text in a cell.

    Word fills one box per line, a little inside the borders or the colour of the cell. Taken
    for borders, such boxes make a row of each line and add narrow columns.
    """
    sides = [s for s in [*lines, *rects] if s["x1"] - s["x0"] < 2]
    found: set[tuple[float, ...]] = set()
    for box in rects:
        if box.get("stroke") or not box.get("fill") or box["x1"] - box["x0"] < 10 or box["bottom"] - box["top"] < 5:
            continue
        middle = (box["top"] + box["bottom"]) / 2
        beside = [s for s in sides if s["top"] <= middle <= s["bottom"]]
        within = any(2 < box["x0"] - r["x0"] < 8 and 2 < r["x1"] - box["x1"] < 8 and r["top"] <= middle <= r["bottom"]
                     and r.get("non_stroking_color") == box.get("non_stroking_color") for r in rects if r.get("fill"))
        if within or any(2 < box["x0"] - s["x1"] < 8 for s in beside) \
                and any(2 < s["x0"] - box["x1"] < 8 for s in beside):
            found.add((box["x0"], box["top"], box["x1"], box["bottom"]))
    return found


def missing_sides(tables: list[Any], edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The outer vertical lines that tables were drawn without.

    Their horizontal lines go on past the last vertical one, and what stands
    there is the first or the last column.
    """
    sides = []
    level = [edge for edge in edges if edge["orientation"] == "h"]
    for table in tables:
        left, top, right, bottom = table.bbox
        borders = sorted({round(y) for row in table.rows for y in (row.bbox[1], row.bbox[3])})
        if len(borders) < 4:
            continue
        inside = [e for e in level if top - 2 <= e["top"] <= bottom + 2]
        for beyond in (True, False):
            ends: dict[int, set[int]] = {}  # how many borders end at the same place outside
            for border in borders:
                near = [e for e in inside if abs(e["top"] - border) < 2]
                reach = left if beyond else right
                for edge in sorted(near, key=lambda e: e["x0"] if not beyond else -e["x1"]):
                    if edge["x0"] <= reach + 2 and edge["x1"] >= reach - 2:
                        reach = min(reach, edge["x0"]) if beyond else max(reach, edge["x1"])
                if abs(reach - (left if beyond else right)) > 12:
                    ends.setdefault(round(reach / 3), set()).add(border)
            place, rows = max(ends.items(), key=lambda item: len(item[1]), default=(0, set()))
            if len(rows) >= max(3, 0.35 * len(borders)):
                x = 3 * place
                sides.append({"object_type": "line", "x0": x, "x1": x, "top": min(rows), "bottom": max(rows),
                              "width": 0, "height": max(rows) - min(rows), "orientation": "v"})
    return sides


def row_names(table: Any, words: list[dict[str, Any]], needed: int = 4) -> dict[int, list[dict[str, Any]]]:
    """Names of the rows that stand to the left of the grid, by row.

    A sheet printed with borders around the numbers only looks like this. Text
    that happens to stand beside a table does not have one short line per row.
    """
    left, top, _, bottom = table.bbox
    beside = [w for w in words if w["x1"] < left + 2 and top < (w["top"] + w["bottom"]) / 2 < bottom]
    if not beside:
        return {}
    names: dict[int, list[dict[str, Any]]] = {}
    for line in _rows(beside):
        middle = (line[0]["top"] + line[0]["bottom"]) / 2
        index = next((i for i, row in enumerate(table.rows)
                      if row.bbox[1] <= middle < min(c[3] for c in row.cells if c)), None)
        if index is None or index in names or len(" ".join(w["text"] for w in line)) > 40 \
                or any(b["x0"] - a["x1"] > a["chars"][0]["size"] for a, b in zip(line, line[1:])):
            return {}
        names[index] = line
    filled = [i for i, row in enumerate(table.rows) if any(
        row.bbox[1] <= (w["top"] + w["bottom"]) / 2 < row.bbox[3] and left <= w["x0"] < table.bbox[2] for w in words)]
    return names if len(names) >= max(needed, 0.6 * len(filled)) else {}


def split_cell(words: list[dict[str, Any]], edges: list[float]) -> list[list[dict[str, Any]]] | None:
    """The words of one drawn cell by column, when lines are missing in it.

    A file may draw the lines between columns only around the column names. The
    cell below them then covers several columns and holds a value for each. A
    sentence that runs across the table goes over an edge without a gap. In a
    cell with many lines, a few may be too long for their column.
    """
    parts: list[list[dict[str, Any]]] = [[] for _ in range(len(edges) + 1)]
    rows = _rows(words)
    long = 0
    for row in rows:
        runs = [[row[0]]]
        for left, right in zip(row, row[1:]):
            if right["x0"] - left["x1"] < 0.6 * left["chars"][0]["size"]:
                runs[-1].append(right)
            else:
                runs.append([right])
        for run in runs:
            crossed = [edge for edge in edges if any(
                w["x0"] < edge - 1 and w["x1"] > edge + 1 for w in run) or any(
                a["x0"] + a["x1"] < 2 * edge < b["x0"] + b["x1"] for a, b in zip(run, run[1:]))]
            if not crossed:
                for word in run:
                    parts[sum(word["x0"] + word["x1"] > 2 * edge for edge in edges)].append(word)
                continue
            start = sum(run[0]["x0"] > edge - 2 for edge in edges)
            long += 1
            if len(crossed) > 1 or not start or run[0]["x0"] > edges[start - 1] + run[0]["chars"][0]["size"]:
                return None
            parts[start] += run
    if long > 0.2 * len(rows) or sum(map(bool, parts)) < (3 if len(rows) > 2 else max(3, len(parts) / 2)):
        return None
    return parts


def stacked_records(columns: list[list[dict[str, Any]]]) -> list[list[str]] | None:
    """The rows of a table that has no lines between them, or None.

    Such a file draws one tall row. Two columns that hold nothing but one value
    on most of their lines tell it from cells with a few lines of text.
    """
    place = {id(word): index for index, column in enumerate(columns) for word in column}
    grid: list[list[str]] = []
    for row in _rows([word for column in columns for word in column]):
        cells: list[list[str]] = [[] for _ in columns]
        for word in row:
            cells[place[id(word)]].append(word["text"])
        grid.append([reading_order(" ".join(cell)) for cell in cells])
    first = next((index for index, cell in enumerate(map(any, zip(*grid))) if cell), 0)
    # A line with text in one later column only goes on with the row above.
    full = [cells for cells in grid if cells[first] or sum(map(bool, cells)) > 1]
    if len(full) < 3:
        return None
    filled = [(index, column) for index, column in enumerate(zip(*full)) if any(column)]
    values = [index for index, column in filled
              if sum(map(bool, column)) >= max(3, 0.6 * len(full))
              and all(is_value(cell) for cell in column if cell)]
    if len(values) < 2 and not (values and len(filled) > 2 and all(all(column) for _, column in filled)):
        return None
    records: list[list[str]] = []
    for cells_of_line in grid:
        text = next(filter(None, cells_of_line))
        # Names at the right of their values, as in Hebrew, may have a line of their own.
        alone = first not in values and not cells_of_line[first] and sum(map(bool, cells_of_line)) == 1
        if records and (alone or text[0].islower()) and not any(cells_of_line[index] for index in values):
            records[-1] = [f"{above} {below}".strip() for above, below in zip(records[-1], cells_of_line)]
        else:
            records.append(cells_of_line)
    return records


def region_lines(words: list[dict[str, Any]], page: int) -> list[Line]:
    lines = [_make_line(row, page) for row in _rows(words)]
    left = min(line.x0 for line in lines)
    # A running title or a page number off to the right is not in the column.
    middle = (left + max(line.x1 for line in lines)) / 2
    ends = sorted(line.x1 for index, line in enumerate(lines)
                  if line.x0 < middle or 0 < index < len(lines) - 1 or len(lines) < 5)
    # The edge most long lines reach, not a single one that sticks out.
    right = ends[min(len(ends) - 1, round(0.95 * (len(ends) - 1)))]
    justified = sum(abs(line.x1 - right) < 1.0 for line in lines) >= max(3, 0.5 * len(lines))
    for line in lines:
        line.column_left, line.column_right = left, right
        line.justified = justified
    return lines


# ----------------------------------------------------------------------
# Paragraphs
# ----------------------------------------------------------------------

def join_lines(first: str, second: str, vocabulary: frozenset[str] = frozenset(),
               keep_hyphens: bool = False) -> str:
    """Two lines of one paragraph as running text, undoing word breaks.

    "anga-" + "jatorul" is one word, "într-" + "adevăr" keeps its hyphen. When
    the document has the word elsewhere, that decides. ``keep_hyphens`` is for
    documents that do not break words.
    """
    first, second = first.rstrip(), second.lstrip()
    if len(first) < 2 or first[-1] not in _HYPHENS or not first[-2].isalnum() or not second:
        return f"{first} {second}".strip()
    head = re.search(r"([^\W\d_]+)$", first[:-1])
    tail = re.match(r"[^\W\d_]+", second)
    if tail is not None and tail.group() in _AND_OR:  # "pre- and postgraduate"
        return f"{first} {second}"
    if head is None or tail is None or not second[0].islower():
        return first + second  # "Cluj-Napoca", "2020-2027"
    if len(head.group(1)) > 1 and head.group(1).isupper():
        return first + second  # "LLM-powered"
    start, end = head.group(1).lower(), tail.group().lower()
    whole, hyphened = start + end, f"{start}-{end}"
    if whole in vocabulary and hyphened not in vocabulary:
        keep = False
    elif hyphened in vocabulary and whole not in vocabulary:
        keep = True
    elif first[-1] == "\u00ad":
        keep = False
    else:
        # A typesetter never leaves one or two letters of a word behind.
        keep = keep_hyphens or len(start) < 2 or len(end) <= 2 or start in _KEEPS_HYPHEN
    return f"{first[:-1]}{'-' if keep else ''}{second}"


def join_in_cell(first: str, second: str, spare: float, digit: float) -> str:
    """Two lines of one table cell. A long number that did not fit is one
    number again: "$278,00" + "0" is "$278,000".

    Two amounts may also stand one below the other, so the second line must
    complete a group of three digits, and the cell must have been too narrow.
    ``spare`` is the width the first line left empty.
    """
    cut = re.search(r"\d([.,])(\d{1,2})$", first)
    # Further groups of three follow the same mark, decimals the other one:
    # "99.0" above "96.3" is not a number cut in two.
    rest = cut and re.match(rf"(\d{{1,2}})(?:[{cut.group(1)}]\d{{3}})*(?![{cut.group(1)}]?\d)(?:[.,]\d+)?[\s%)]*$", second)
    if cut and rest and len(cut.group(2)) + len(rest.group(1)) == 3 and spare < 12 + digit:
        return first + second
    return join_lines(first, second)


def words_of(lines: list[Line]) -> frozenset[str]:
    """Whole words of a document, hyphenated ones included, for join_lines."""
    words: set[str] = set()
    for line in lines:
        found = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*(?!-?$)", line.text.lower())
        words.update(found)
    return frozenset(words)


def usual_leading(lines: list[Line]) -> dict[float, float]:
    """The most common distance between two lines, for each font size."""
    distances: dict[float, Counter[float]] = {}
    for a, b in zip(lines, lines[1:]):
        if a.page == b.page and a.size == b.size and 0 < b.bottom - a.bottom < 3 * a.size:
            distances.setdefault(a.size, Counter())[round(b.bottom - a.bottom)] += 1
    return {size: counts.most_common(1)[0][0] for size, counts in distances.items()}


def _changes_weight(last: Line, line: Line) -> bool:
    """Whether a bold line meets one that is not. A line that only begins or
    ends in bold, such as "Term: the contract runs", goes on in the other."""
    return (last.bold or line.bold) and last.ends_bold != line.starts_bold


def _is_short_title(line: Line) -> bool:
    """Whether a line such as "Article 2", in the letters of the text, is a
    title. The end of a paragraph can be as short, but ends its sentence."""
    width = line.column_right - line.column_left
    return line.column_right - line.x1 > 0.5 * width and line.text[:1].isupper() \
        and len(line.text.split()) <= 6 and line.text[-1:].isalnum()


def same_paragraph(paragraph: Paragraph, line: Line, starts_item: bool,
                   leading: dict[float, float]) -> bool:
    """Whether a line continues the paragraph right above it."""
    last = paragraph.lines[-1]
    if starts_item or last.repeated != line.repeated or abs(last.size - line.size) > 0.6 or _changes_weight(last, line):
        return False
    usual = max(leading.get(line.size, 1.2 * line.size), line.size)
    ended = _SENTENCE_END.search(last.text) is not None and not line.text[:1].islower()
    distance = line.bottom - last.bottom
    if distance > (1.15 if ended else 1.35) * usual or distance <= 0:
        return False
    if ended and (_OUTLINE_NUMBER.match(line.text) or re.match(r"\[\d{1,3}\]\s*\S", line.text)):
        return False  # the next clause or the next note
    if ended and _is_short_title(line):
        return False
    first = paragraph.lines[0]
    if first.label_end is not None:
        if abs(line.x0 - first.label_end) < 2:
            return True  # the text beside a label goes on under itself
        if line.label_end is not None and abs(line.x0 - first.x0) < 2:
            return False  # the next label
    if last.bold and line.is_centred and last.is_centred:
        return True  # a title over two lines, cut where it looks best
    # If its first word had room on the line above, the break was meant.
    room = last.column_right - last.x1
    if last.justified and room > max(1.5, 0.25 * line.size):
        return False  # only the last line of a justified paragraph is short
    if room > line.first_word_width + (0.35 if ended else 0.6) * line.size:
        return False
    # Books and laws mark a new paragraph by indenting its first line.
    indented = line.x0 - last.x0
    hanging = len(paragraph.lines) == 1
    return hanging or not 0.8 * line.size < indented < 6 * line.size


def goes_on(paragraph: Paragraph, following: Paragraph) -> bool:
    """Whether a paragraph cut by a column or page break goes on in another."""
    last, first = paragraph.lines[-1], following.lines[0]
    if last.repeated != first.repeated or abs(last.size - first.size) > 0.6 or _changes_weight(last, first):
        return False
    if first.text[:1].islower():
        return True
    if last.page == first.page and first.top - last.bottom > 2 * last.size:
        return False  # further down the page, not at the top of the next column
    return last.is_full and not _SENTENCE_END.search(last.text)
