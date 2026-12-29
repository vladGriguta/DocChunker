"""
What a reader sees in a Word file, read straight from its XML.

Real contracts and reports hold more than plain paragraphs: tracked insertions,
content controls, text boxes, footnotes, field results and numbers that Word
generates on screen ("Art. 12.", "7.3", "(a)"). Those are part of the document
for its reader, so they are read here.

Left out on purpose: deleted text, field codes, comments and the table of
contents (it repeats the headings).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from docchunker.processors.docx_package import WordFile, qn

W_P, W_TBL, W_TR, W_TC = qn("w:p"), qn("w:tbl"), qn("w:tr"), qn("w:tc")
W_SDT, W_SDT_CONTENT = qn("w:sdt"), qn("w:sdtContent")
W_VAL, W_ID = qn("w:val"), qn("w:id")
W_PPR = qn("w:pPr")
W_TXBX = qn("w:txbxContent")
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
MC_ALTERNATE, MC_CHOICE, MC_FALLBACK = (
    f"{_MC}AlternateContent", f"{_MC}Choice", f"{_MC}Fallback",
)
MATH_TEXT = "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"

#: Wrappers that hold ordinary content and add nothing visible themselves.
_WRAPPERS = {qn("w:body"), qn("w:ins"), qn("w:moveTo"), qn("w:smartTag"), qn("w:customXml")}
#: Content that is not on the page (or is handled separately).
_SKIPPED = {
    qn("w:del"), qn("w:moveFrom"), qn("w:pPr"), qn("w:rPr"), qn("w:instrText"),
    qn("w:delText"), qn("w:rt"), qn("w:sdtPr"), W_TXBX,
}
_BREAKS = {qn("w:cr"): "\n", qn("w:tab"): "\t", qn("w:ptab"): "\t",
           qn("w:noBreakHyphen"): "-"}
_HEADING_NAME = re.compile(r"^heading(?:\s+(\d+))?(?:\s|$)")
_NOTE_KINDS = {qn("w:footnoteReference"): "footnote", qn("w:endnoteReference"): "endnote"}


def _val(element: Any, tag: str) -> str | None:
    """``w:val`` of the child ``tag``, or None when either is missing."""
    child = element.find(qn(tag)) if element is not None else None
    return child.get(W_VAL) if child is not None else None


def _int(value: str | None, default: int | None = None) -> int | None:
    try:
        return int(value) if value is not None else default
    except ValueError:
        return default


def is_on(properties: Any, tag: str) -> bool:
    """An on/off setting. Google Docs writes the ones that are off as well."""
    child = properties.find(qn(tag)) if properties is not None else None
    return child is not None and child.get(W_VAL, "1") not in ("0", "false", "off")


def _visible_branch(alternate: Any) -> Any:
    """Word stores some objects twice (new and legacy format). Pick one."""
    choice = alternate.find(MC_CHOICE)
    return choice if choice is not None else alternate.find(MC_FALLBACK)


# ----------------------------------------------------------------------
# Walking the document
# ----------------------------------------------------------------------

def _is_contents_table(sdt: Any) -> bool:
    gallery = next(sdt.iter(qn("w:docPartGallery")), None)
    return gallery is not None and gallery.get(W_VAL) == "Table of Contents"


def iter_blocks(container: Any) -> Iterator[Any]:
    """Paragraph and table elements of a body, cell or text box, in order."""
    for child in container.iterchildren():
        if child.tag in (W_P, W_TBL):
            yield child
        elif child.tag == W_SDT:
            content = child.find(W_SDT_CONTENT)
            if content is not None and not _is_contents_table(child):
                yield from iter_blocks(content)
        elif child.tag in _WRAPPERS:
            yield from iter_blocks(child)
        elif child.tag == MC_ALTERNATE:
            branch = _visible_branch(child)
            if branch is not None:
                yield from iter_blocks(branch)


def _iter_parts(container: Any, wanted: str) -> Iterator[Any]:
    """Rows of a table or cells of a row, also inside content controls."""
    for child in container.iterchildren():
        if child.tag == wanted:
            yield child
        elif child.tag == W_SDT:
            content = child.find(W_SDT_CONTENT)
            if content is not None:
                yield from _iter_parts(content, wanted)
        elif child.tag in _WRAPPERS:
            yield from _iter_parts(child, wanted)


def iter_rows(table: Any) -> Iterator[Any]:
    """Table rows, without rows deleted under track changes."""
    for row in _iter_parts(table, W_TR):
        properties = row.find(qn("w:trPr"))
        if properties is None or properties.find(qn("w:del")) is None:
            yield row


def iter_cells(row: Any) -> Iterator[Any]:
    return _iter_parts(row, W_TC)


def text_boxes(paragraph: Any) -> list[Any]:
    """Text box contents anchored in a paragraph, each one once."""
    boxes: list[Any] = []

    def visit(element: Any) -> None:
        for child in element.iterchildren():
            if child.tag == W_TXBX:
                boxes.append(child)
            elif child.tag == MC_ALTERNATE:
                branch = _visible_branch(child)
                if branch is not None:
                    visit(branch)
            else:
                visit(child)

    visit(paragraph)
    return boxes


# ----------------------------------------------------------------------
# Footnotes and endnotes
# ----------------------------------------------------------------------

class Notes:
    """Footnotes and endnotes, numbered in the order they are cited."""

    def __init__(self, word_file: WordFile):
        self._texts: dict[tuple[str, str], str] = {}
        self._numbers: dict[tuple[str, str], str] = {}
        self._cited = {"footnote": 0, "endnote": 0}
        for kind, root in (("footnote", word_file.footnotes), ("endnote", word_file.endnotes)):
            if root is not None:
                self._load(kind, root)

    def _load(self, kind: str, root: Any) -> None:
        for note in root.iterchildren(qn(f"w:{kind}")):
            if note.get(qn("w:type")) in (None, "normal"):
                # Paragraphs of the note, also those in a table inside it.
                text = " ".join(" ".join(paragraph_text(p) for p in note.iter(W_P)).split())
                self._texts[(kind, note.get(W_ID))] = text

    def cite(self, kind: str, note_id: str) -> tuple[str, str] | None:
        """The mark shown in the text and the note itself, or None if empty."""
        key = (kind, note_id)
        if not self._texts.get(key):
            return None
        if key not in self._numbers:
            self._cited[kind] += 1
            number = self._cited[kind]
            self._numbers[key] = str(number) if kind == "footnote" else to_roman(number).lower()
        mark = f"[{self._numbers[key]}]"
        return mark, f"{mark} {self._texts[key]}"


# ----------------------------------------------------------------------
# Text of one paragraph
# ----------------------------------------------------------------------

def paragraph_text(paragraph: Any, notes: Notes | None = None,
                   cited: list[str] | None = None) -> str:
    """Text a reader sees in one paragraph.

    With ``notes``, footnote marks are added to the text and each cited note
    is appended to ``cited``.
    """
    parts: list[str] = []

    def visit(element: Any) -> None:
        for child in element.iterchildren():
            tag = child.tag
            if tag in _SKIPPED or not isinstance(tag, str):
                continue
            if tag == qn("w:t") or tag == MATH_TEXT:
                parts.append(child.text or "")
            elif tag in _BREAKS:
                parts.append(_BREAKS[tag])
            elif tag == qn("w:br"):
                if child.get(qn("w:type")) in (None, "textWrapping"):
                    parts.append("\n")
            elif tag in _NOTE_KINDS:
                note = notes.cite(_NOTE_KINDS[tag], child.get(W_ID)) if notes else None
                if note:
                    parts.append(note[0])
                    if cited is not None:
                        cited.append(note[1])
            elif tag == MC_ALTERNATE:
                branch = _visible_branch(child)
                if branch is not None:
                    visit(branch)
            else:
                visit(child)

    visit(paragraph)
    return "".join(parts)


# ----------------------------------------------------------------------
# Formatting
# ----------------------------------------------------------------------

def formatted_runs(paragraph: Any) -> Iterator[tuple[str, bool, float | None]]:
    """Text, boldness and font size set directly on each run of a paragraph."""
    for run in paragraph.iterchildren(qn("w:r")):
        text = "".join(t.text or "" for t in run.iterchildren(qn("w:t"))).strip()
        if text:
            properties = run.find(qn("w:rPr"))
            size = _val(properties, "w:sz")  # in half points
            yield (text,
                   is_on(properties, "w:b"),
                   float(size) / 2 if size and size.replace(".", "", 1).isdigit() else None)


# ----------------------------------------------------------------------
# Styles
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class StyleInfo:
    """What a paragraph style says about structure, base styles included."""

    name: str = ""
    heading_level: int | None = None
    num_id: int | None = None
    num_level: int | None = None
    style_ids: tuple[str, ...] = ()


class Styles:
    """Looks up structure (heading level, numbering) through base styles."""

    def __init__(self, word_file: WordFile):
        self._elements: dict[str, Any] = {}
        self._cache: dict[str | None, StyleInfo] = {}
        self._default: str | None = None
        styles = word_file.styles.iterchildren(qn("w:style")) if word_file.styles is not None else ()
        for style in styles:
            style_id = style.get(qn("w:styleId"))
            self._elements[style_id] = style
            if style.get(qn("w:type")) == "paragraph" and \
                    style.get(qn("w:default")) in ("1", "true", "on"):
                self._default = style_id

    def normal_size(self) -> float | None:
        """Font size of the default paragraph style in points, when set."""
        style = self._elements.get(self._default) if self._default else None
        size = _val(style.find(qn("w:rPr")), "w:sz") if style is not None else None
        return float(size) / 2 if size and size.isdigit() else None

    def element(self, style_id: str | None) -> Any:
        return self._elements.get(style_id) if style_id is not None else None

    def of(self, paragraph: Any) -> StyleInfo:
        style_id = _val(paragraph.find(W_PPR), "w:pStyle")
        if style_id not in self._elements:
            style_id = self._default
        if style_id not in self._cache:
            self._cache[style_id] = self._resolve(style_id)
        return self._cache[style_id]

    def _resolve(self, style_id: str | None) -> StyleInfo:
        chain: list[Any] = []
        seen: set[str] = set()
        while style_id in self._elements and style_id not in seen:
            seen.add(style_id)
            chain.append(self._elements[style_id])
            style_id = _val(chain[-1], "w:basedOn")
        if not chain:
            return StyleInfo()

        heading_level: int | None = None
        num_id: int | None = None
        num_level: int | None = None
        heading_known = False
        for style in chain:
            properties = style.find(qn("w:pPr"))
            outline = _int(_val(properties, "w:outlineLvl"))
            if not heading_known:
                named = _HEADING_NAME.match((_val(style, "w:name") or "").lower())
                if outline is not None:
                    # 0 to 8 are heading levels, 9 means body text.
                    heading_level = outline + 1 if outline < 9 else None
                    heading_known = True
                elif named:
                    heading_level = int(named.group(1) or 1)
                    heading_known = True
            numbering = properties.find(qn("w:numPr")) if properties is not None else None
            if numbering is not None:
                if num_id is None:
                    num_id = _int(_val(numbering, "w:numId"))
                if num_level is None:
                    num_level = _int(_val(numbering, "w:ilvl"))
        return StyleInfo(
            name=_val(chain[0], "w:name") or "",
            heading_level=heading_level,
            num_id=num_id,
            num_level=num_level,
            style_ids=tuple(style.get(qn("w:styleId")) for style in chain),
        )

    def heading_level(self, paragraph: Any) -> int | None:
        """1-based heading level, from the paragraph itself or its style."""
        own = _int(_val(paragraph.find(W_PPR), "w:outlineLvl"))
        if own is not None:
            return own + 1 if own < 9 else None
        return self.of(paragraph).heading_level


# ----------------------------------------------------------------------
# Automatic numbering
# ----------------------------------------------------------------------

def to_roman(number: int) -> str:
    if not 0 < number < 4000:
        return str(number)
    result = ""
    for value, letters in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
                           (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
                           (5, "V"), (4, "IV"), (1, "I")):
        count, number = divmod(number, value)
        result += letters * count
    return result


def _to_letters(number: int) -> str:
    """1 -> a, 26 -> z, 27 -> aa, 28 -> bb: the way Word counts."""
    if number < 1:
        return str(number)
    repeat, index = divmod(number - 1, 26)
    return chr(ord("a") + index) * (repeat + 1)


def _format_number(number: int, number_format: str) -> str:
    if number_format == "lowerLetter":
        return _to_letters(number)
    if number_format == "upperLetter":
        return _to_letters(number).upper()
    if number_format == "lowerRoman":
        return to_roman(number).lower()
    if number_format == "upperRoman":
        return to_roman(number)
    if number_format == "decimalZero":
        return f"{number:02d}"
    if number_format == "none":
        return ""
    return str(number)


@dataclass(frozen=True)
class _Level:
    start: int
    number_format: str
    text: str
    restart: int | None
    legal: bool


@dataclass(frozen=True)
class ListPosition:
    """Where a paragraph sits in Word's numbering.

    ``label`` is the generated number as printed ("7.3", "(a)", "Art. 12."),
    or None for bullets and for numbering that is not defined in the file.
    """

    num_id: int
    level: int
    label: str | None


class Numbering:
    """Recomputes the numbers Word prints in front of paragraphs.

    They are not stored as text in the file, so a reader that skips them loses
    exactly what people cite: article, clause and step numbers.
    """

    def __init__(self, word_file: WordFile, styles: Styles):
        self._styles = styles
        self._levels: dict[int, dict[int, _Level]] = {}
        self._abstract_of: dict[int, str] = {}
        self._start_overrides: dict[int, dict[int, int]] = {}
        self._style_levels: dict[tuple[int, str], int] = {}
        self._counters: dict[str, dict[int, int]] = {}
        self._started: set[int] = set()
        if word_file.numbering is not None:
            self._load(word_file.numbering)

    def _load(self, root: Any) -> None:
        abstracts = {a.get(qn("w:abstractNumId")): a
                     for a in root.iterchildren(qn("w:abstractNum"))}
        nums = {_int(n.get(qn("w:numId"))): n for n in root.iterchildren(qn("w:num"))}
        for num_id, num in nums.items():
            if num_id is None:
                continue
            abstract_id = self._follow_style_link(_val(num, "w:abstractNumId"), abstracts, nums)
            abstract = abstracts.get(abstract_id) if abstract_id is not None else None
            if abstract is None or abstract_id is None:
                continue
            levels: dict[int, _Level] = {}
            for level in abstract.iterchildren(qn("w:lvl")):
                self._read_level(num_id, level, levels)
            for override in num.iterchildren(qn("w:lvlOverride")):
                index = _int(override.get(qn("w:ilvl")), 0) or 0
                redefined = override.find(qn("w:lvl"))
                if redefined is not None:
                    self._read_level(num_id, redefined, levels)
                start = _int(_val(override, "w:startOverride"))
                if start is not None:
                    self._start_overrides.setdefault(num_id, {})[index] = start
            self._levels[num_id] = levels
            self._abstract_of[num_id] = abstract_id

    def _follow_style_link(self, abstract_id: str | None, abstracts: dict[str, Any],
                           nums: dict[int | None, Any]) -> str | None:
        """A list style keeps its levels in another definition. Go there."""
        for _ in range(5):
            link = _val(abstracts.get(abstract_id), "w:numStyleLink") if abstract_id else None
            style = self._styles.element(link)
            if style is None:
                break
            properties = style.find(qn("w:pPr"))
            numbering = properties.find(qn("w:numPr")) if properties is not None else None
            num = nums.get(_int(_val(numbering, "w:numId")))
            if num is None:
                break
            abstract_id = _val(num, "w:abstractNumId")
        return abstract_id

    def _read_level(self, num_id: int, element: Any, levels: dict[int, _Level]) -> None:
        index = _int(element.get(qn("w:ilvl")), 0) or 0
        start = _int(_val(element, "w:start"), 1)
        levels[index] = _Level(
            start=1 if start is None else start,
            number_format=_val(element, "w:numFmt") or "decimal",
            text=_val(element, "w:lvlText") or "",
            restart=_int(_val(element, "w:lvlRestart")),
            legal=is_on(element, "w:isLgl"),
        )
        linked = _val(element, "w:pStyle")
        if linked:
            self._style_levels[(num_id, linked)] = index

    def position(self, paragraph: Any) -> tuple[int, int] | None:
        """(numbering id, 0-based level) of a paragraph, or None."""
        style = self._styles.of(paragraph)
        own = self._own(paragraph)
        num_id = _int(_val(own, "w:numId"))
        level = _int(_val(own, "w:ilvl"))
        if num_id is None:
            num_id = style.num_id
            if num_id is not None and level is None:
                # A level linked to the style wins over the one stored in it
                # (ECMA-376, 17.9.23).
                level = next((self._style_levels[(num_id, s)] for s in style.style_ids
                              if (num_id, s) in self._style_levels), style.num_level)
        if num_id is None and own is not None:
            num_id = -1
        if not num_id:  # 0 switches off numbering inherited from the style
            return None
        return num_id, level or 0

    @staticmethod
    def _own(paragraph: Any) -> Any:
        properties = paragraph.find(W_PPR)
        return properties.find(qn("w:numPr")) if properties is not None else None

    @staticmethod
    def _only_ends_section(paragraph: Any) -> bool:
        """Word keeps a section break in a paragraph. When there is nothing else in it, no number is
        printed for it or counted, even if its style is a numbered heading."""
        properties = paragraph.find(W_PPR)
        return (properties is not None and properties.find(qn("w:sectPr")) is not None
                and paragraph.find(qn("w:r")) is None and not "".join(paragraph.itertext()).strip())

    def is_direct(self, paragraph: Any) -> bool:
        """True when the paragraph itself, not its style, sets the numbering."""
        return self._own(paragraph) is not None

    def is_bullet(self, num_id: int, index: int) -> bool:
        """True for bullets and for numbering the file does not define."""
        level = self._levels.get(num_id, {}).get(index)
        return level is None or level.number_format == "bullet"

    def advance(self, paragraph: Any) -> ListPosition | None:
        """Count this paragraph and return its place. Call once per paragraph."""
        position = self.position(paragraph)
        if position is None or self._only_ends_section(paragraph):
            return None
        num_id, index = position
        levels = self._levels.get(num_id, {})
        level = levels.get(index)
        if level is None:
            return ListPosition(num_id, index, None)

        counters = self._counters.setdefault(self._abstract_of[num_id], {})
        if num_id not in self._started:
            self._started.add(num_id)
            for overridden, start in self._start_overrides.get(num_id, {}).items():
                counters[overridden] = start - 1
        counters[index] = counters.get(index, level.start - 1) + 1
        for deeper in [d for d in counters if d > index]:
            restart = levels[deeper].restart if deeper in levels else None
            if restart is None or restart > index:
                del counters[deeper]

        if level.number_format == "bullet":
            return ListPosition(num_id, index, None)

        def number(match: re.Match[str]) -> str:
            wanted = int(match.group(1)) - 1
            source = levels.get(wanted)
            if source is None:
                return ""
            value = counters.get(wanted, source.start)
            return _format_number(value, "decimal" if level.legal else source.number_format)

        label = " ".join(re.sub(r"%(\d)", number, level.text).split())
        return ListPosition(num_id, index, label or None)
