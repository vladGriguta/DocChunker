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

_BOLD_FONT = re.compile(r"bold|black|heavy|semibd|demi", re.IGNORECASE)
_HYPHENS = "-\u2010\u00ad"
_UNITS = {"m", "cm", "mm", "km", "dm", "ha", "mp"}
#: Prefixes that keep their hyphen in Romanian ("într-adevăr").
_KEEPS_HYPHEN = {"într", "dintr", "printr", "nemai", "ex", "non"}
_AND_OR = {"and", "or", "și", "sau", "ori", "und", "oder", "bzw", "et", "ou", "e", "y", "o"}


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
    column_right: float = 0.0

    @property
    def is_full(self) -> bool:
        """True when nothing more fitted on this line, up to a short word."""
        return self.x1 > self.column_right - 1.5 * self.size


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


def body_size(lines: list[Line]) -> float:
    """The font size most of the text is set in."""
    counts = _weighted(lines)
    return counts.most_common(1)[0][0] if counts else 12.0


# ----------------------------------------------------------------------
# Characters and lines
# ----------------------------------------------------------------------

def without_doubles(chars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drops letters drawn twice at almost the same place to look bold."""
    seen: set[tuple[str, int, int]] = set()
    kept = []
    for char in chars:
        x, y = round(char["x0"]), round(char["top"])
        if char["text"].strip():
            if any((char["text"], x + dx, y + dy) in seen for dx in (0, -1, 1) for dy in (0, -1, 1)):
                continue
            seen.add((char["text"], x, y))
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
            marked.append(char)
            in_run = False
            continue
        count += 1
        control = char["text"][0] not in "(\ufffd"
        if control or not in_run:
            marked.append({**char, "text": " " if control else "\ufffd"})
        in_run = not control
    return marked, count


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
        text=" ".join(_word_text(word, size, baseline) for word in row),
        x0=row[0]["x0"],
        x1=max(word["x1"] for word in row),
        top=min(word["top"] for word in row),
        bottom=max(word["bottom"] for word in row),
        size=size,
        bold=bool(chars) and bold >= 0.8 * len(chars),
        first_word_width=row[0]["x1"] - row[0]["x0"],
        page=page,
    )


# ----------------------------------------------------------------------
# Columns
# ----------------------------------------------------------------------

def _find_gutter(rows: list[list[dict[str, Any]]]) -> float | None:
    """The x position between two text columns, or None.

    A gutter is an empty strip at the same place on many lines, with real text
    on both sides: each side is wide and its lines mostly fill it. That keeps
    list markers, forms and tables without borders in one piece.
    """
    left = min(w["x0"] for row in rows for w in row)
    right = max(w["x1"] for row in rows for w in row)
    width = right - left
    gaps: list[tuple[float, float, int]] = []
    for index, row in enumerate(rows):
        for a, b in zip(row, row[1:]):
            if b["x0"] - a["x1"] >= max(8.0, 0.8 * (a["bottom"] - a["top"])):
                gaps.append((a["x1"], b["x0"], index))
    best: tuple[int, float] | None = None
    for x in {round((a + b) / 2) for a, b, _ in gaps}:
        if not left + 0.2 * width < x < right - 0.2 * width:
            continue
        support = len({i for a, b, i in gaps if a + 2 < x < b - 2})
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
    for widths in (lefts, rights):
        if not widths or sorted(widths)[len(widths) // 2] < 0.6 * max(widths) \
                or max(widths) < 0.2 * width:
            return None
    return gutter


def reading_regions(words: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Words split into regions that are read one after the other."""
    if not words:
        return []
    rows = _rows(words)
    gutter = _find_gutter(rows) if len(rows) >= 3 else None
    if gutter is None:
        return [words]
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


def _cells(rows: list[list[dict[str, Any]]], columns: list[tuple[float, float]]) -> list[list[str]]:
    """Text of every column on every line."""
    lines = []
    for row in rows:
        cells = [""] * len(columns)
        for word in row:
            middle = (word["x0"] + word["x1"]) / 2
            index = min(range(len(columns)), key=lambda i: max(columns[i][0] - middle, middle - columns[i][1], 0))
            cells[index] = f"{cells[index]} {word['text']}".strip()
        lines.append(cells)
    return lines


def _band_rows(band: list[list[dict[str, Any]]], columns: list[tuple[float, float]]) -> list[list[str]]:
    """The table rows in a group of text lines.

    Either every line with something in the first column starts a row, or the
    whole group is one row whose cells run over several lines.
    """
    lines = _cells(band, columns)
    starts = [bool(cells[0]) for cells in lines]
    shared = sum(sum(map(bool, cells)) > 1 for cells in lines)
    restarts = sum(not a and b for a, b in zip(starts, starts[1:]))
    if len(lines) < 3 or not (restarts or all(starts) and shared >= 0.8 * len(lines)):
        starts = [True] + [False] * (len(lines) - 1)
    else:
        # Lines inside a cell stand closer together than two rows.
        gaps = [min(w["top"] for w in b) - max(w["bottom"] for w in a) for a, b in zip(band, band[1:])]
        between = sorted(gap for gap, start in zip(gaps, starts[1:]) if start)
        usual = between[len(between) // 2] if between else 0.0
        starts = [True] + [start and gap > 0.6 * usual - 0.5 for start, gap in zip(starts[1:], gaps)]

    rows: list[list[str]] = []
    for start, line in zip(starts, lines):
        if start:
            rows.append(line)
        else:
            rows[-1] = [join_lines(a, b) if a and b else a or b for a, b in zip(rows[-1], line)]
    return rows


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
    for row in rows:
        alone = len(_intervals([row], gutter))
        if count:
            together = len(_intervals([*blocks[-1], row], gutter))
            if together >= max(3, 0.7 * count):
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
        texts = [row for band in run for row in _band_rows(band, columns)]
        compact = len(texts) > len(run)
        filled = [sum(map(bool, cells)) for cells in texts]
        if sum(count > 1 for count in filled) < 0.7 * len(texts):
            continue
        if compact:
            average = [sum(len(cells[i]) for cells in texts) / len(texts) for i in range(len(columns))]
            is_table = len(texts) >= 3 and min(average) <= 12
        else:
            is_table = len(texts) >= 2 or len(columns) >= 4 and len(lines_of_run) >= 2
        if is_table:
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


def region_lines(words: list[dict[str, Any]], page: int) -> list[Line]:
    lines = [_make_line(row, page) for row in _rows(words)]
    ends = sorted(line.x1 for line in lines)
    # The edge most long lines reach, not a single one that sticks out.
    right = ends[min(len(ends) - 1, round(0.95 * (len(ends) - 1)))]
    for line in lines:
        line.column_right = right
    return lines


# ----------------------------------------------------------------------
# Paragraphs
# ----------------------------------------------------------------------

def join_lines(first: str, second: str, vocabulary: frozenset[str] = frozenset()) -> str:
    """Two lines of one paragraph as running text, undoing word breaks.

    "anga-" + "jatorul" is one word, "într-" + "adevăr" keeps its hyphen. When
    the document has the word elsewhere, that decides.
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
        keep = len(start) < 2 or len(end) <= 2 or start in _KEEPS_HYPHEN
    return f"{first[:-1]}{'-' if keep else ''}{second}"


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


def same_paragraph(paragraph: Paragraph, line: Line, starts_item: bool,
                   leading: dict[float, float]) -> bool:
    """Whether a line continues the paragraph right above it."""
    last = paragraph.lines[-1]
    if starts_item or abs(last.size - line.size) > 0.6 or last.bold != line.bold:
        return False
    usual = max(leading.get(line.size, 1.2 * line.size), line.size)
    if line.bottom - last.bottom > 1.35 * usual or line.bottom <= last.bottom:
        return False
    if last.bold:
        return True  # a title over two lines
    # If its first word had room on the line above, the break was meant.
    room = last.column_right - last.x1
    if room > line.first_word_width + 0.6 * line.size:
        return False
    # Books and laws mark a new paragraph by indenting its first line.
    indented = line.x0 - last.x0
    hanging = len(paragraph.lines) == 1
    return hanging or not 0.8 * line.size < indented < 6 * line.size


def goes_on(paragraph: Paragraph, following: Paragraph) -> bool:
    """Whether a paragraph cut by a column or page break goes on in another."""
    last, first = paragraph.lines[-1], following.lines[0]
    if abs(last.size - first.size) > 0.6 or last.bold != first.bold:
        return False
    if first.text[:1].islower():
        return True
    return last.is_full and not re.search(r"[.!?:;…][\"'”’»)]*$", last.text)
