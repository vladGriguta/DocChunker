"""Reads a DOCX file into a hierarchy of headings, paragraphs, lists and tables."""

from __future__ import annotations

import copy
import itertools
import logging
import re
from collections import Counter
from collections.abc import Iterator
from typing import Any, BinaryIO, Union

from docchunker.processors.docx_package import UnreadableWordFile, WordFile, qn
from docchunker.processors.docx_text import (
    W_P,
    W_PPR,
    W_VAL,
    Notes,
    Numbering,
    Styles,
    formatted_runs,
    is_on,
    iter_blocks,
    iter_cells,
    iter_rows,
    paragraph_text,
    text_boxes,
)
from docchunker.processors.hierarchy import build_hierarchy
from docchunker.processors.tables import MergedCell, repeat_below, table_element
from docchunker.utils.text_utils import PAGE_NUMBER

logger = logging.getLogger(__name__)

#: Numbering id for lists recognised by style name or by a typed marker.
UNKNOWN_LIST = -1


class DocxParser:
    """Parses DOCX to a hierarchical structure of elements.

    Heading detection works in two layers:

    1. **Styled headings** are always used when present: ``Heading 1``, any
       style based on one, or any outline level set in Word (what Word's own
       navigation pane shows). They take absolute precedence: if a document
       has one, no heading inference is performed.
    2. **Inferred headings** (see :meth:`_infer_heading_levels`) kick in only
       for documents that use no heading styles at all — the common case of
       authors faking headings with bold text, larger fonts, ALL-CAPS lines or
       "2.3.1 Title"-style numbering. Inference is deliberately conservative:
       false negatives merely lose some context, while a false positive would
       corrupt the heading context of everything below it.

    Numbers that Word generates ("Art. 12.", "7.3", "(a)") are part of the
    text of headings and table cells, and the ``label`` of list items.
    """

    # ---- Heading inference thresholds (conservative on purpose) -----------
    #: Inferred headings must be short.
    MAX_INFERRED_HEADING_LENGTH = 80
    #: Some templates use heading styles for whole clauses. Longer than this
    #: it is body text, not a title to repeat above every chunk.
    MAX_STYLED_HEADING_LENGTH = 200
    #: Fraction of run characters that must be bold for "dominantly bold".
    MIN_BOLD_RATIO = 0.8
    #: Minimum number of letters for the ALL-CAPS signal to apply.
    MIN_ALL_CAPS_LETTERS = 4
    #: Heading levels are capped at this depth.
    MAX_HEADING_LEVEL = 6
    #: Fallback body font size (Word default) when none can be measured.
    DEFAULT_BODY_FONT_SIZE_PT = 11.0
    #: If more than this fraction of paragraphs qualify as headings, the
    #: emphasis signals are considered unreliable and nothing is inferred.
    MAX_CANDIDATE_RATIO = 0.5
    #: The ratio guard above only applies to documents at least this long.
    MIN_PARAGRAPHS_FOR_RATIO_GUARD = 8

    #: A heading must not end like a sentence or list-ish fragment.
    SENTENCE_END_CHARS = ('.', ',', ';', ':', '!', '?')
    #: Textual bullet markers disqualify a paragraph from heading inference.
    BULLET_PREFIXES = ('- ', '• ', '* ')
    #: Matches "1 Title", "2. Title", "2.3 Title", "2.3.1 Title", ...
    NUMBERING_PREFIX_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")
    #: Typed list numbers: "1. text", "1) text", "1.2. text", "1.2 Text".
    #: Dates ("24.12.2026"), amounts ("10.000 lei") and decimals ("1.5 million")
    #: are not list numbers.
    TYPED_NUMBER_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)([.)]?)\s+(\S)")

    def __init__(self, infer_headings: bool = True):
        """
        Args:
            infer_headings: When True (default), infer headings from formatting
                in documents that contain no styled headings. Styled documents
                are never affected by this flag.
        """
        self.current_heading_level = 0
        self.infer_headings = infer_headings
        self._inferred_heading_levels: dict[Any, int] = {}

    def apply(self, file_input: Union[str, BinaryIO]) -> list[dict[str, Any]]:
        """Parse DOCX and return a hierarchical list of element dictionaries.

        Args:
            file_input: Either a file path (str) or a file-like object (BinaryIO)

        Raises:
            ValueError: If the file is not a readable DOCX, for example because
                it is password protected or an old .doc file.
        """
        # What is learned about one document lives in a copy, so that threads
        # can share a parser.
        return copy.copy(self)._read(file_input)

    def _read(self, file_input: Union[str, BinaryIO]) -> list[dict[str, Any]]:
        word_file = WordFile(file_input)
        self.current_heading_level = 0
        self._styles = Styles(word_file)
        self._numbering = Numbering(word_file, self._styles)
        self._notes = Notes(word_file)
        self._inferred_heading_levels = (
            self._infer_heading_levels(word_file.document) if self.infer_headings else {}
        )
        try:
            return build_hierarchy(itertools.chain(
                self._read_page_furniture(word_file), self._read_blocks(word_file.document)))
        except RecursionError as error:  # hundreds of tables inside each other
            raise UnreadableWordFile() from error

    # ------------------------------------------------------------------
    # Heading inference for unstyled documents
    # ------------------------------------------------------------------

    def _infer_heading_levels(self, document: Any) -> dict[Any, int]:
        """Infer heading levels for documents that use no heading styles.

        Rules (deterministic, applied in this order):

        1. **Styled headings win.** If any paragraph has a heading style or an
           outline level, return an empty mapping — inference is fully disabled.
        2. **Candidate filter.** A paragraph may be a heading only if it passes
           all structural checks (:meth:`_heading_signal_features`): short
           (<= ``MAX_INFERRED_HEADING_LENGTH`` chars), does not end with
           sentence punctuation, contains at least one letter, and is not a
           list item (no numbering XML, no list style, no bullet prefix).
           One kind of list item does pass: a line numbered by Word that
           introduces what follows (see :meth:`_introduces_section`).
        3. **Emphasis requirement.** A structural candidate qualifies only if
           it also carries at least one emphasis signal: dominantly bold runs,
           an explicit font size larger than the body text, or ALL-CAPS text.
           A lone short paragraph is never a heading.
        4. **Level assignment precedence** (first match wins):
           a. numbering depth: ``"2.3.1 Title"`` -> level 3;
           b. font-size tier: distinct qualifying sizes sorted descending map
              to levels 1, 2, ...;
           c. bold-only / caps-only at body size -> one level deeper than the
              deepest font-size tier (level 1 when there are no tiers).
        5. **Ratio guard.** If more than ``MAX_CANDIDATE_RATIO`` of the
           document's paragraphs qualify, the signals are deemed unreliable
           (e.g. a fully bold document) and nothing is inferred.

        Returns:
            Mapping from paragraph XML element to inferred level.
        """
        elements = [e for e in iter_blocks(document) if e.tag == W_P]
        if any(self._styles.heading_level(e) is not None for e in elements):
            return {}

        with_text = [(e, text) for e in elements if (text := paragraph_text(e).strip())]
        candidates: list[dict[str, Any]] = []
        body_sizes: list[float] = []
        for index, (paragraph, text) in enumerate(with_text):
            following = with_text[index + 1][0] if index + 1 < len(with_text) else None
            features = self._heading_signal_features(paragraph, text, following)
            if features is None:
                body_sizes.extend(self._explicit_run_sizes(paragraph))
            else:
                candidates.append(features)

        if not candidates:
            return {}

        body_size = self._body_font_size(body_sizes)

        qualified = [
            f for f in candidates
            if f['bold'] or f['all_caps'] or
            (f['size'] is not None and f['size'] > body_size + 0.1)
        ]
        if not qualified:
            return {}
        if (len(with_text) >= self.MIN_PARAGRAPHS_FOR_RATIO_GUARD and
                len(qualified) > len(with_text) * self.MAX_CANDIDATE_RATIO):
            logger.debug(
                "Heading inference aborted: %d of %d paragraphs look like headings",
                len(qualified), len(with_text),
            )
            return {}

        tier_sizes = sorted(
            {f['size'] for f in qualified
             if f['size'] is not None and f['size'] > body_size + 0.1},
            reverse=True,
        )
        level_by_size = {size: index + 1 for index, size in enumerate(tier_sizes)}
        default_level = min(len(tier_sizes) + 1, self.MAX_HEADING_LEVEL)

        inferred_levels: dict[Any, int] = {}
        for features in qualified:
            if features['numbering_depth'] > 0:
                level = min(features['numbering_depth'], self.MAX_HEADING_LEVEL)
            elif features['size'] in level_by_size:
                level = level_by_size[features['size']]
            else:
                level = default_level
            inferred_levels[features['element']] = level
        return inferred_levels

    def _heading_signal_features(self, paragraph: Any, text: str,
                                 following: Any = None) -> dict[str, Any] | None:
        """Return heading signal features for a paragraph, or None if the
        paragraph fails the structural checks and can never be a heading."""
        if len(text) > self.MAX_INFERRED_HEADING_LENGTH:
            return None
        if text.endswith(self.SENTENCE_END_CHARS):
            return None
        if not any(char.isalpha() for char in text):
            return None
        if text.startswith(self.BULLET_PREFIXES):
            return None

        bold = self._is_dominantly_bold(paragraph)
        letters = [char for char in text if char.isalpha()]
        all_caps = (
            len(letters) >= self.MIN_ALL_CAPS_LETTERS
            and all(char.isupper() for char in letters)
        )
        numbering_match = self.NUMBERING_PREFIX_RE.match(text)
        numbering_depth = numbering_match.group(1).count('.') + 1 if numbering_match else 0

        # List items (Word numbering or list styles) are never headings, except
        # a numbered bold or ALL-CAPS line that introduces the text below it.
        position = self._numbering.position(paragraph)
        if position is not None:
            if not (bold or all_caps) or not self._introduces_section(paragraph, following):
                return None
            numbering_depth = position[1] + 1
        elif self._is_list_style(self._styles.of(paragraph).name):
            return None

        sizes = self._explicit_run_sizes(paragraph)
        return {
            'element': paragraph,
            'bold': bold,
            'all_caps': all_caps,
            'size': max(sizes) if sizes else None,
            'numbering_depth': numbering_depth,
        }

    def _introduces_section(self, paragraph: Any, following: Any) -> bool:
        """True for "5. Payment terms" in bold, numbered by Word, with ordinary
        text or deeper items under it. That is a title, not a list entry."""
        if following is None or self._is_dominantly_bold(following):
            return False
        num_id, level = self._numbering.position(paragraph) or (0, 0)
        if self._numbering.is_bullet(num_id, level):
            return False
        below = self._numbering.position(following)
        return below is None or (below[0] == num_id and below[1] > level)

    def _is_dominantly_bold(self, paragraph: Any) -> bool:
        """True when at least MIN_BOLD_RATIO of the run characters are bold."""
        lengths = [(len(text), bold) for text, bold, _ in formatted_runs(paragraph)]
        total = sum(length for length, _ in lengths)
        return total > 0 and sum(length for length, bold in lengths if bold) / total >= self.MIN_BOLD_RATIO

    def _explicit_run_sizes(self, paragraph: Any) -> list[float]:
        """Explicit font sizes (in points) of the paragraph's non-empty runs."""
        return [size for _, _, size in formatted_runs(paragraph) if size is not None]

    def _body_font_size(self, body_sizes: list[float]) -> float:
        """Most common explicit body-text font size, with sensible fallbacks."""
        if body_sizes:
            return Counter(body_sizes).most_common(1)[0][0]
        return self._styles.normal_size() or self.DEFAULT_BODY_FONT_SIZE_PT

    # ------------------------------------------------------------------
    # From XML to a flat list of elements
    # ------------------------------------------------------------------

    def _read_page_furniture(self, word_file: WordFile) -> Iterator[dict[str, Any]]:
        """Page headers and footers, once, without page numbers. They may be
        the only place that gives the number or the version of a document."""
        seen = set()
        for root in word_file.headers_and_footers:
            for paragraph in root.iter(W_P):
                text = " ".join(paragraph_text(paragraph).split())
                key = re.sub(r"\d+", "#", text)
                if text and key not in seen and not PAGE_NUMBER.match(text):
                    seen.add(key)
                    yield self._paragraph_element(text)

    def _read_blocks(self, container: Any) -> Iterator[dict[str, Any]]:
        """Elements of a body or text box in reading order. Notes follow the
        paragraph or table that cites them, text boxes the one they hang on."""
        for block in iter_blocks(container):
            cited: list[str] = []
            boxes: list[Any] = []
            if block.tag == W_P:
                if self._is_contents_entry(block):
                    continue
                element = self._process_paragraph(block, cited)
                boxes = text_boxes(block)
            else:
                element = self._process_table(block, cited)
            if element is not None:
                yield element
            for note in cited:
                # Under a numbered clause the note stays with that clause.
                yield {**self._paragraph_element(note), "continues_list": True}
            for box in boxes:
                yield from self._read_blocks(box)

    def _is_contents_entry(self, paragraph: Any) -> bool:
        """Lines of a table of contents or of figures repeat other text."""
        name = self._styles.of(paragraph).name.lower()
        return name.startswith("toc ") or name == "table of figures"

    @staticmethod
    def _is_list_style(style_name: str) -> bool:
        name = style_name.lower()
        if name.startswith(("list paragraph", "list continue")):
            return False  # indented text, not an entry of its own
        return 'list' in name or 'bullet' in name or 'number' in name

    def _paragraph_element(self, text: str) -> dict[str, Any]:
        return {"type": "paragraph", "level": max(self.current_heading_level, 0), "content": text}

    def _process_paragraph(self, paragraph: Any, cited: list[str]) -> dict[str, Any] | None:
        """Turn a paragraph into a heading, list item or paragraph element.

        Returns None when it shows nothing on the page.
        """
        # Counting happens for every paragraph, so later numbers stay right.
        position = self._numbering.advance(paragraph)
        label = position.label if position else None
        plain = paragraph_text(paragraph).strip()

        level = self._styles.heading_level(paragraph)
        if level is None:
            level = self._inferred_heading_levels.get(paragraph)
        if level is not None and plain and len(plain) <= self.MAX_STYLED_HEADING_LENGTH:
            paragraph_text(paragraph, self._notes, cited)
            self.current_heading_level = level
            return {
                "type": "heading",
                "level": level,
                "content": f"{label} {plain}" if label else plain,
            }

        text = paragraph_text(paragraph, self._notes, cited).strip()
        if not text:
            return None

        style_name = self._styles.of(paragraph).name
        # Word's own "List Bullet 2" is a separate list for every level. The
        # digit in the name is what tells the nesting.
        by_style = self._is_list_style(style_name) and not self._numbering.is_direct(paragraph)
        if position is not None and not by_style:
            return {
                "type": "list_item",
                "level": position.level,
                "content": text,
                "num_id": position.num_id,
                "label": label,
            }

        typed_level = self._typed_marker_level(text)
        if by_style or typed_level is not None:
            depth = re.search(r"\s([2-9])$", style_name)
            if typed_level is None:
                typed_level = int(depth.group(1)) - 1 if depth else 0
            else:
                label = ""  # already in the text
            return {
                "type": "list_item",
                "level": typed_level,
                "content": text,
                "num_id": UNKNOWN_LIST,
                "label": label,
            }

        element = self._paragraph_element(text)
        if self._is_indented(paragraph, style_name):
            element["continues_list"] = True
        return element

    def _typed_marker_level(self, text: str) -> int | None:
        """List level of a paragraph that starts with a typed marker, or None."""
        if text.startswith(self.BULLET_PREFIXES):
            return 0
        match = self.TYPED_NUMBER_RE.match(text)
        if match is None:
            return None
        number, closing, first = match.groups()
        depth = number.count('.')
        if not closing and (depth == 0 or not first.isupper()):
            return None
        return depth

    @staticmethod
    def _is_indented(paragraph: Any, style_name: str) -> bool:
        if style_name.lower().startswith(("list paragraph", "list continue")):
            return True
        properties = paragraph.find(W_PPR)
        indent = properties.find(qn("w:ind")) if properties is not None else None
        if indent is None:
            return False
        left = indent.get(qn("w:left")) or indent.get(qn("w:start")) or "0"
        return left.lstrip("-").isdigit() and int(left) > 0

    def _process_table(self, table: Any, cited: list[str]) -> dict[str, Any] | None:
        """Turn a table into an element, or None when it is empty."""
        rows = self._table_rows(table, cited)
        if not any(any(row) for row in rows):
            return None
        columns = max(len(row) for row in rows)
        header_rows = 0
        for tr in iter_rows(table):
            if not is_on(tr.find(qn("w:trPr")), "w:tblHeader"):
                break
            header_rows += 1
        return table_element([row + [""] * (columns - len(row)) for row in rows],
                             level=max(self.current_heading_level, 0), header_rows=header_rows)

    def _table_rows(self, table: Any, cited: list[str]) -> list[list[str]]:
        """Cell texts by row and column. A merged cell is repeated in every
        column and, unless it is long, every row that it covers, so each value
        keeps its header."""
        rows: list[list[str]] = []
        for tr in iter_rows(table):
            above = rows[-1] if rows else []
            properties = tr.find(qn("w:trPr"))
            row = [""] * self._grid_gap(properties, "w:gridBefore")
            for tc in iter_cells(tr):
                cell_properties = tc.find(qn("w:tcPr"))
                merge = cell_properties.find(qn("w:vMerge")) if cell_properties is not None else None
                if merge is not None and merge.get(W_VAL) in (None, "continue"):
                    text = repeat_below(str(above[len(row)])) if len(row) < len(above) else ""
                else:
                    text = self._cell_text(tc, cited)
                row.append(text)
                row += [MergedCell(text)] * (self._grid_gap(cell_properties, "w:gridSpan") - 1)
            rows.append(row + [""] * self._grid_gap(properties, "w:gridAfter"))
        return rows

    @staticmethod
    def _grid_gap(properties: Any, tag: str) -> int:
        element = properties.find(qn(tag)) if properties is not None else None
        value = element.get(W_VAL) if element is not None else None
        return int(value) if value and value.isdigit() else 0

    def _cell_text(self, cell: Any, cited: list[str]) -> str:
        """Everything in a cell on one line: paragraphs, numbers, inner tables."""
        parts: list[str] = []
        for block in iter_blocks(cell):
            if block.tag == W_P:
                position = self._numbering.advance(block)
                if position is not None and position.label:
                    parts.append(position.label)
                parts.append(paragraph_text(block, self._notes, cited))
                parts.extend(self._cell_text(box, cited) for box in text_boxes(block))
            else:
                inner = [" / ".join(filter(None, row)) for row in self._table_rows(block, cited)]
                parts.append("; ".join(filter(None, inner)))
        return " ".join(" ".join(parts).split())
