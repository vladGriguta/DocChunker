"""Questions over pages of financial reports, with what a chunk must hold to answer them.

    python -I benchmarks/datasets/finance.py    # download once, 175 MB, and count

The documents are the whole test split of TAT-DQA (Zhu et al. 2022, CC BY 4.0): 277 PDFs
of one or two pages out of annual reports. Its answers were kept back until January 2024.

The annotation says at which words of the page an answer stands, and where every word is.
It does not say which row and column a value belongs to, so that is read off the positions:

    table  the value, the name of its row and the names above its column
    text   the sentence that holds the answer
    both   a question that needs values of a table and sentences

A name set in several lines gives one string for each line, because the lines of names that
stand side by side are mixed in the text of a PDF. A question that needs several places has
``evidence_groups`` instead of ``evidence``: every group must stand in one chunk, but not
all groups in the same one.

A question is dropped when its evidence is not certain. ``load`` counts why in ``DROPPED``.
"""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
import urllib.request
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HOME = Path(__file__).resolve().parents[2] / "data" / "backtest" / "finance"
SOURCE = "https://huggingface.co/datasets/next-tat/TAT-DQA/resolve/bc46208b22f0bfe47152c98fd0938d238ce868c2"
ANSWERS, PAGES = "tatdqa_dataset_test_gold.json", "tatdqa_docs_test.zip"

#: Why questions were left out by the last ``load``.
DROPPED: Counter[str] = Counter()

YEAR = r"(?:19|20)\d\d"
DATE = rf"(?:(?:FY\s?)?{YEAR}|FY\s?\d\d|{YEAR}[/-]\d\d(?:\d\d)?|[0-3]?\d,(?:\s+{YEAR})?)"
UNITS = (r"(?:in|of|us|u|a|nz|hk|nt|rmb|usd|eur|gbp|rm|s|m|bn|k|000s?|thousands?|millions?|billions?|dollars?|except|"
         r"percentages?|per|share|data|amounts?|and|unaudited|audited|restated|[$€£¥%'’‘(),.\s])*")


class Unclear(Exception):
    """The evidence of a question cannot be told for certain."""


@dataclass(frozen=True)
class Word:
    text: str
    left: float
    top: float
    right: float
    bottom: float
    block: str = ""


@dataclass(frozen=True)
class Cell:
    """Words of one line with no wide gap between them."""

    words: tuple[Word, ...]

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)

    @property
    def left(self) -> float:
        return self.words[0].left

    @property
    def right(self) -> float:
        return max(word.right for word in self.words)

    def over(self, left: float, right: float) -> bool:
        return self.left < right and left < self.right


Line = list[Cell]


# --- the documents ---------------------------------------------------------

def _download(name: str) -> None:
    target = HOME / name
    if target.exists():
        return
    HOME.mkdir(parents=True, exist_ok=True)
    part = target.with_name(name + ".part")
    with urllib.request.urlopen(f"{SOURCE}/{name}", timeout=120) as answer, part.open("wb") as file:
        shutil.copyfileobj(answer, file)
    part.rename(target)


def fetch() -> None:
    _download(ANSWERS)
    _download(PAGES)
    target = HOME / "test"
    if target.exists():
        return
    part = HOME / "test.part"
    part.mkdir(exist_ok=True)
    with zipfile.ZipFile(HOME / PAGES) as archive:
        for name in archive.namelist():
            # Only names of this form are written, so nothing can leave the folder.
            if found := re.fullmatch(r"test/([0-9a-f]{32}\.(?:pdf|json))", name):
                (part / found[1]).write_bytes(archive.read(name))
    part.rename(target)


# --- the evidence ----------------------------------------------------------

def _plain(text: str) -> str:
    text = re.sub("[\u2010-\u2015\u2212\ufffe\x02]", "-", unicodedata.normalize("NFKC", text)).casefold()
    return re.sub(r"\s", "", text).translate(str.maketrans("’‘“”", "''\"\""))


def _is_value(text: str) -> bool:
    """An amount, or a sign that stands for one; a year is not an amount."""
    parts = [part for part in re.sub(r"[$€£¥%()]", " ", text).split() if part not in ("US", "A", "C", "RM", "x")]
    amounts = [bool(re.fullmatch(r"[-–—+]?(\d[\d.,]*[x*]?)?[-–—]?|n/?[am]|n\.m\.|nil", part, re.I)) for part in parts]
    return all(amounts) and not _is_name(text)


def _digits(text: str) -> str:
    return re.sub(r"[^\d.,]", "", text)


def _is_name(text: str) -> bool:
    return bool((re.search(r"[^\W\d_]{2}", text) and not re.fullmatch(r"\W*(n/?[am]|nil|US|RM)\W*[\d.,\W]*", text, re.I)) or re.fullmatch(rf"\W*{DATE}(\W+{DATE})*(\W*\(\w\))*\W*", text)
                and not re.search(r"[$€£¥%]", text))


def _lines(words: list[Word]) -> list[Line]:
    """The words of a page as lines from top to bottom, each cut into cells at wide gaps."""
    rows: list[list[Word]] = []
    for word in sorted((w for w in words if w.right > w.left), key=lambda w: w.top + w.bottom):
        middle = (word.top + word.bottom) / 2
        if rows and rows[-1][0].top < middle < rows[-1][0].bottom:
            rows[-1].append(word)
        else:
            rows.append([word])
    lines = []
    for row in rows:
        row.sort(key=lambda w: w.left)
        cells = [[row[0]]]
        for word in row[1:]:
            before = cells[-1][-1]
            wide = word.left - before.right > 0.8 * (word.bottom - word.top)
            amounts = re.search(r"(\d[)%]*|^[-–—])$", before.text) and re.match(r"[($€£¥-]*\d|[$€£¥]", word.text)
            if amounts and not re.fullmatch(r"\(\w{1,2}\)", word.text):
                cells.append([word])  # two amounts are two columns, however close they stand
            elif not wide or re.fullmatch(r"\W*[$€£¥]\W*|\(", before.text) or re.fullmatch(r"[)%]+", word.text):
                cells[-1].append(word)
            else:
                cells.append([word])
        lines.append([Cell(tuple(cell)) for cell in cells])
    return lines


def _name(cell: Cell) -> str:
    """The text of a cell without a unit before it, a note mark after it, or the dots that lead on."""
    text = re.sub(r"[\s.\ufffd…]*(\.\s?\.|\s\.|[\ufffd…])[\s.\ufffd…]*$", "", cell.text)
    return re.sub(r"^\(in [^)]*\)\s*(?=\S)|(\s\(\w{1,2}\))+$", "", text)


def _top(line: Line) -> float:
    return min(cell.words[0].top for cell in line)


def _height(line: Line) -> float:
    return line[0].words[0].bottom - line[0].words[0].top


def _is_body(line: Line) -> bool:
    return any(_is_value(cell.text) for cell in line[1:] or line)


def _columns(lines: list[Line], at: int) -> list[tuple[float, float]]:
    """Left and right ends of the columns of amounts in the table around a line."""
    found: list[tuple[float, float]] = []
    for step in (-1, 1):
        place = at
        while 0 <= place < len(lines):
            line = lines[place]
            if place != at and abs(_top(line) - _top(lines[place - step])) > 3 * _height(line):
                break
            if _is_body(line):
                found += [(cell.left, cell.right) for cell in line if _is_value(cell.text)]
            elif sum(_is_name(cell.text) for cell in line) > 1:
                break  # the names above this table, or above the next one
            place += step
    columns: list[tuple[float, float]] = []
    for left, right in sorted(found):
        if columns and left < columns[-1][1]:
            columns[-1] = columns[-1][0], max(right, columns[-1][1])
        else:
            columns.append((left, right))
    return columns


def _is_period(text: str) -> bool:
    """Words over all years of a table, such as "Year ended December 31,"."""
    many = r"((for )?the )?(fiscal |three |six |nine |twelve |\d+ )*(years?|months|weeks|quarters?|periods?)( ended| ending|$)"
    return bool(re.match(rf"({many}|as (of|at)\b)", text, re.I)) and not re.search(YEAR, text)


def _column_names(lines: list[Line], at: int, value: Cell) -> list[str]:
    columns = _columns(lines, at)
    own = next((c for c in columns if value.over(*c)), (value.left, value.right))
    others = [c for c in columns if c != own]
    names: list[str] = []
    wide: list[str] = []
    beside = 0  # names up to the last line that names other columns as well
    below = None
    last = _top(lines[at])
    for line in reversed(lines[:at]):
        top, height = _top(line), _height(line)
        if last - top > 3 * height:
            break
        last = top
        if below is not None and below - top > 2.2 * height:
            break
        above = [cell for cell in line if cell.over(*own)]
        beyond = [cell for cell in line if cell.right > columns[0][0] - 3 * height] if columns else []
        if not above and own in columns and len(beyond) == len(columns) > 1:
            above = [beyond[columns.index(own)]]  # set to one side of the amounts: they pair in order
        amounts = _is_body(line)
        if amounts or not above:
            if below is not None and (amounts or len(line) > 1):
                break
            if len(line) == 1 and len(line[0].words) > 12:
                break
            continue
        cell = above[0]
        if len(above) > 1 or len(cell.words) > 12:
            break
        spans = [c for c in others if cell.over(*c)]
        unit = re.fullmatch(UNITS, cell.text, re.I) and not re.fullmatch(r"amounts?", cell.text, re.I)
        if unit or not _is_name(cell.text):
            below = top if below is not None else None
            continue
        if cell.left < min(c[0] for c in [own, *others]) and cell is line[0] and spans:
            break  # a title or a sentence over the whole table
        (wide if spans else names).append(_name(cell))
        if not spans:
            if len(columns) < 2 or any(c.over(*other) for c in line for other in others):
                beside = len(names)
            twins = [c for c in line if c is not cell and _plain(c.text) == _plain(cell.text)]
            period = _is_period(names[-1])
            if period and len(names) > 1 and not twins:
                names.pop()  # set over several columns, and this one happens to be in the middle
            if twins and len(names) == 1:
                wide.append("")  # the same name stands over another column: what is above both is needed
        below = top
    names = [name for name in names[:beside] if re.search(rf"[^\W\d_]{{2}}|{YEAR}", name)]  # what stands alone above them is a name of the whole table
    if not names:
        raise Unclear("no name above the column")
    if "" in wide:
        wide = [name for name in wide if not _is_period(name)]
        if len(names) == 1 and not any(wide):
            raise Unclear("two columns of one name")
        names += [name for name in wide if name]
    elif not re.search(YEAR, " ".join(names)):
        names += [name for name in wide if re.search(YEAR, name)][:1]
    return names[::-1]


def _row_names(lines: list[Line], at: int, value: Cell) -> list[str]:
    label = next((c for c in lines[at] if c.words[0].block == value.words[-1].block and _is_name(c.text)), lines[at][0])
    if label.left >= value.left or not _is_name(label.text):
        raise Unclear("no name before the row")
    names = [_name(label)]
    height = label.words[0].bottom - label.words[0].top

    def goes_on(place: int, upper: str, lower: str) -> bool:
        other = lines[place]
        distance = abs(other[0].words[0].top - label.words[0].top)
        return (len(other) == 1 and distance < 1.9 * height and other[0].left < value.left
                and bool(re.match(r"[a-z(&]", lower) or re.search(r"(,|\b(and|of|for|the|to|in|on|from|by|with|or))$", upper)))

    if at and goes_on(at - 1, lines[at - 1][0].text, label.text):
        names.insert(0, _name(lines[at - 1][0]))
    if at + 1 < len(lines) and goes_on(at + 1, label.text, lines[at + 1][0].text):
        names.append(_name(lines[at + 1][0]))
    if re.match(r"[a-z]", names[0]):
        raise Unclear("the name of the row is cut")
    return names


def _ends(block: dict[str, Any]) -> list[int]:
    """Where a sentence, a heading or a point of a list can end in the text of a block."""
    text = block["text"]
    stop = r"(?<!\b[A-Z])(?<!\b(?:No|Mr|Ms|Dr|vs))(?<!\b(?:Inc|Ltd))(?<!\bCorp)[.?!][”\"’)]?\s+(?=[A-Z“\"(•])|\s(?=•)"
    ends = [found.end() for found in re.finditer(stop, text)]
    boxes, words = block["words"]["bbox_list"], block["words"]["word_list"]
    left, right = min(box[0] for box in boxes), max(box[2] for box in boxes)
    position = 0
    for word, box, after, below in zip(words, boxes, words[1:], boxes[1:], strict=False):
        position += len(word) + 1
        # A line that stops far from the right side is the last one of its paragraph.
        if below[1] >= box[3] - 2 and box[2] < left + 0.75 * (right - left) and re.match(r"[A-Z“•]", after):
            ends.append(position)
    return ends


def _sentence(block: dict[str, Any], start: int, end: int) -> str:
    """The sentence, or sentences, around a part of a block."""
    ends = _ends(block)
    left = max((place for place in ends if place <= start), default=0)
    right = min((place for place in ends if place >= end), default=len(block["text"]))
    sentence: str = block["text"][left:right].strip("• ")
    amounts = r"[$€£(]*\d[\d.,]*[%)]*"
    if len(sentence.split()) < 4 or re.search(rf"(^|\s){amounts}\s+{amounts}\s+{amounts}(\s|$)", sentence):  # a row of a table
        raise Unclear("neither a sentence nor a cell")
    return sentence


def _word(text: str, box: list[float], block: dict[str, Any]) -> Word:
    left, top, right, bottom = box
    return Word(text, left, top, right, bottom, block["uuid"])


def _is_prose(block: dict[str, Any]) -> bool:
    """Running text: at least eight words in small letters, and few amounts among them."""
    words = block["words"]["word_list"]
    small = sum(bool(re.search(r"[a-z]", word)) for word in words)
    return small >= 8 and sum(_is_value(word) for word in words) < 0.2 * small


def _place(block: dict[str, Any], lines: list[Line], running: set[str], start: int, end: int) -> tuple[str, list[str]]:
    """Kind and evidence of the answer that stands at these characters of a block."""
    text = block["text"]
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    answer = text[start:end]
    if not answer:
        raise Unclear("no place in the annotation")
    if re.search(r"\d[.,]?$", text[:start]) and answer[0].isdigit() or re.match(r"\d", text[end:]) and answer[-1].isdigit():
        raise Unclear("a part of another number")  # found by looking for "3.5" in "123.5"
    if not re.search(r"[^\W\d_]{2}|\d\D*\d", answer):
        raise Unclear("a value of one digit")
    position, words = 0, []
    for word, box in zip(block["words"]["word_list"], block["words"]["bbox_list"], strict=True):
        if position < end and start < position + len(word):
            words.append(_word(word, box, block))
        position += len(word) + 1
    at = next((i for i, line in enumerate(lines) if any(words[0] in cell.words for cell in line)), None)
    if at is None:
        raise Unclear("no place in the annotation")
    cell = next(cell for cell in lines[at] if words[0] in cell.words)
    before = lines[at][lines[at].index(cell) - 1] if cell is not lines[at][0] else None
    alone = _is_value(cell.text) and (before is None or cell.left - before.right > 0.8 * (words[0].bottom - words[0].top))
    if _is_prose(block) and not alone:
        return "text", [_sentence(block, start, end)]
    if not set(words) <= set(cell.words):
        raise Unclear("neither a sentence nor a cell")
    if not _is_value(cell.text):
        raise Unclear("the answer is a name or a text in a table")
    # The annotation was made by looking for the value, so it can point at the wrong one of two.
    same = [c for line in lines for c in line if _is_value(c.text) and _digits(c.text) == _digits(cell.text)]
    if len(same) > 1:
        raise Unclear("the value stands in several cells")
    # Text beside a table is on the same lines, but not a part of it.
    lines = [[c for c in line if c.words[0].block not in running - {block["uuid"]}] for line in lines]
    at -= sum(not line for line in lines[:at])
    lines = [line for line in lines if line]
    return "table", [answer, *_row_names(lines, at, cell), *_column_names(lines, at, cell)]


def _question(question: dict[str, Any], places: dict[str, tuple[dict[str, Any], list[Line], set[str]]], text: str) -> dict[str, Any]:
    if question["answer_type"] == "count":
        raise Unclear("counting")
    if question["req_comparison"]:
        raise Unclear("comparison of values that are not annotated")
    marks = [json.dumps(mapping) for mapping in question["block_mapping"]]
    if len(set(marks)) < len(marks):
        raise Unclear("the value stands in several cells")
    kinds: set[str] = set()
    groups: list[list[str]] = []
    answers: list[str] = []
    for mapping in question["block_mapping"]:
        for block, (start, end) in mapping.items():
            if block not in places:
                raise Unclear("no place in the annotation")
            answers.append(_plain(places[block][0]["text"][start:end]))
            kind, evidence = _place(*places[block], start, end)
            kinds.add(kind)
            if evidence not in groups:
                groups.append(evidence)
    bare = [{text.strip("$€£¥()% ") for text in texts} for texts in (map(_plain, question["facts"]), answers)]
    if not groups or not bare[0] <= bare[1]:
        raise Unclear("no place in the annotation")
    if len({tuple(group[1:]) for group in groups if len(group) > 1}) < sum(len(group) > 1 for group in groups):
        raise Unclear("two values under the same names")
    if question["answer_type"] == "arithmetic":
        known = {number for answer in answers for number in re.findall(r"\d[\d.,]*", answer)}
        used = re.findall(r"\d[\d.,]*", question["derivation"])
        if any(number not in known and not re.fullmatch(r"\d{1,2}|100", number) for number in used):
            raise Unclear("a number of the calculation is not annotated")
    if not all(_plain(string) in text for group in groups for string in group):
        raise Unclear("not in the text of the PDF")
    result = {"id": question["uid"], "question": question["question"], "kind": "both" if len(kinds) > 1 else kinds.pop()}
    return {**result, "evidence": groups[0]} if len(groups) == 1 else {**result, "evidence_groups": groups}


def load() -> list[dict[str, Any]]:
    import pypdfium2

    DROPPED.clear()
    documents = []
    for entry in json.loads((HOME / ANSWERS).read_text(encoding="utf-8")):
        name = entry["doc"]["uid"]
        if not re.fullmatch(r"[0-9a-f]{32}", name):
            raise ValueError(f"unexpected name of a document: {name!r}")
        path = HOME / "test" / f"{name}.pdf"
        with pypdfium2.PdfDocument(path) as pdf:
            text = _plain(" ".join(page.get_textpage().get_text_bounded() for page in pdf))
        if len(text) < 100:
            DROPPED["a scan without text"] += len(entry["questions"])
            continue
        places = {}
        for page in json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))["pages"]:
            lines = _lines([_word(word, box, block) for block in page["blocks"] for word, box in
                            zip(block["words"]["word_list"], block["words"]["bbox_list"], strict=True)])
            running = {block["uuid"] for block in page["blocks"] if _is_prose(block)}
            places.update({block["uuid"]: (block, lines, running) for block in page["blocks"]})
        questions = []
        for question in entry["questions"]:
            try:
                questions.append(_question(question, places, text))
            except Unclear as reason:
                DROPPED[str(reason)] += 1
        if questions:
            documents.append({"id": f"finance/{name}", "path": str(path), "questions": questions})
    return documents


if __name__ == "__main__":
    fetch()
    found = load()
    kinds = Counter(question["kind"] for document in found for question in document["questions"])
    print(f"{len(found)} documents, {sum(kinds.values())} questions: {dict(kinds)}")
    for reason, count in DROPPED.most_common():
        print(f"{count:5} dropped: {reason}")
