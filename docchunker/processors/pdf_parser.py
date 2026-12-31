"""
PDF parser that rebuilds the structure of a document from its pages.

Headings, lists, tables and paragraphs come out in the same hierarchical format
as from DocxParser. Text is read with pdfplumber, which like every other
dependency of this library has a permissive licence.
"""

from __future__ import annotations

import copy
import re
import warnings
from collections import Counter
from typing import Any, BinaryIO, Optional, Union

import pdfplumber
from pdfplumber.utils import extract_text, extract_words

from docchunker.processors.hierarchy import build_hierarchy
from docchunker.processors.document_chunker import DocumentChunker
from docchunker.processors.pdf_column_names import names_above, without_stripes
from docchunker.processors.pdf_layout import (
    backgrounds,
    Line,
    Paragraph,
    body_size,
    goes_on,
    is_running_text,
    join_in_cell,
    join_lines,
    mark_underlined,
    mark_unreadable,
    missing_sides,
    open_tables,
    rarely_hyphenates,
    reading_direction,
    reading_regions,
    region_lines,
    rest_of_row,
    row_names,
    same_paragraph,
    split_cell,
    split_off_slanted,
    stacked_records,
    turned_upright,
    usual_leading,
    without_doubles,
    without_fifth_lines,
    without_line_numbers,
    words_of,
)
from docchunker.processors.pdf_named_tables import Spans, label_lists, named_tables
from docchunker.processors.pdf_second_reader import SecondReader, rebuild
from docchunker.processors.tables import MergedCell, TableRow, has_amount, is_value, repeat_below, table_element, without_empty_columns
from docchunker.utils.text_utils import PAGE_NUMBER, reading_order

# Whitespace-like characters PDF exporters insert around list markers
# (regular whitespace plus zero-width/non-breaking characters such as U+200B).
_MARKER_WS = "\\s\u200b\u200e\u200f\u00a0\ufeff"
# A line starting with one of these characters is a bullet list item.
# The last one stands for a letter of a font that does not say what it draws:
# alone in front of a line, that is a bullet.
_BULLET_CHARS = "•●○▪▫◦‣▸▶►⁃■□◆◇➢➤➔✓✔✗✘·*–\\-−\uf0b7\uf0a7\uf0d8\uf0fc\ufffd"
BULLET_ITEM_RE = re.compile(rf"^[{_MARKER_WS}]*[{_BULLET_CHARS}][{_MARKER_WS}]+(\S.*)$", re.DOTALL)
NUMBERED_ITEM_RE = re.compile(rf"^[{_MARKER_WS}]*(\d{{1,3}}[.)])[{_MARKER_WS}]+(\S.*)$", re.DOTALL)
_SECTION_NUMBER = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)\.?\s+\S")
#: "12", "(12)", "A-3" or "3/14", and not the number of an invoice.
_PAGE_COUNT = re.compile(r"\W*(?:[^\W\d_]{1,2}[-–.]?)?([1-9]\d{0,3})\W*(?:/\W*\d{1,4}\W*)?")
_CONTENTS_LINE = re.compile(r"(?:[.…·_]\s?){4,}\s*\d+$")
#: Dots that lead the eye from a name to its value.
_LEADERS = re.compile(r"\s*(?:[.…]\s?){6,}")
#: Large or bold, this is how to reach someone and not what follows is about.
_ADDRESS = re.compile(r"\S@\S+\.\w|https?://|www\.")

#: One item of a page: a paragraph of text or a table.
_Item = Union[Paragraph, "dict[str, Any]"]


class PdfParser:
    """Parses PDF documents to a hierarchical structure of elements."""

    #: Text this much larger than the body text is a heading.
    HEADING_SIZE_RATIO = 1.15
    #: Longer than this, large or bold text is a paragraph.
    MAX_HEADING_LENGTH = 150
    MAX_HEADING_LEVEL = 6

    def apply(self, file_input: Union[str, BinaryIO]) -> list[dict[str, Any]]:
        """Parse PDF and return a hierarchical list of element dictionaries.

        Args:
            file_input: Either a file path (str) or a file-like object (BinaryIO)

        Raises:
            ValueError: If the file is password protected or not a readable PDF.

        Warns:
            UserWarning: If pages hold no readable text, for example scans, or
                if a damaged file could be read only in part.
        """
        # What is learned about one document lives in a copy, so that threads
        # can share a parser.
        return copy.copy(self)._read(file_input)

    def _read(self, file_input: Union[str, BinaryIO]) -> list[dict[str, Any]]:
        document, source = self._open(file_input)
        second = SecondReader(source)
        try:
            with document:
                pages: list[dict[str, Any]] = []
                margins: list[float] = []
                for number, page in enumerate(document.pages):
                    pages.append(self._read_page(page, number, second, margins,
                                                 self._columns_at_end(pages[-1]) if pages else None))
                    page.close()
        finally:
            second.close()
        self._warn_about_missing_text(pages)

        items = self._join_pages(pages)
        # A repeated header or footer is about the whole document, not about
        # the section it happens to stand in on its first page.
        outside: dict[str, list[dict[str, Any]]] = {"header": [], "footer": []}
        inside: list[_Item] = []
        for item in items:
            place = item.lines[0].repeated if isinstance(item, Paragraph) and item.lines else ""
            if place and isinstance(item, Paragraph) and not self._is_heading(item):
                outside[place].append({"type": "paragraph", "level": 0, "content": item.text,
                                       "page": item.lines[0].page + 1, "children": []})
            else:
                inside.append(item)
        # A long footer, such as the details of a company, stays at the end.
        body = build_hierarchy(self._to_elements(inside))
        if sum(len(line["content"]) for line in outside["footer"]) > DocumentChunker.MAX_SCRAP:
            return [*outside["header"], *body, *outside["footer"]]
        return [*outside["header"], *outside["footer"], *body]

    @staticmethod
    def _open(file_input: Any) -> tuple[Any, Any]:
        problem: Exception | None = None
        try:
            document = pdfplumber.open(file_input)
            if document.pages:
                return document, file_input
        except FileNotFoundError:
            raise
        except Exception as error:
            if any("PDFPassword" in type(e).__name__ for e in (error, *error.args)):
                raise ValueError("This PDF is password protected. Remove the password first.") from error
            problem = error
        try:
            rebuilt = rebuild(file_input)
            document = pdfplumber.open(rebuilt)
            if not document.pages:
                raise ValueError("no pages")
        except Exception as error:
            raise ValueError("This file cannot be read as PDF. It may be damaged.") from (problem or error)
        if problem is not None:
            warnings.warn("This PDF is damaged. The chunks hold only what could be recovered.",
                          UserWarning, stacklevel=6)
        return document, rebuilt

    # ------------------------------------------------------------------
    # One page
    # ------------------------------------------------------------------

    def _read_page(self, page: Any, number: int, second: SecondReader,
                   margins: list[float], before: Optional[Spans]) -> dict[str, Any]:
        try:
            page = self._turned(page)
            fills = backgrounds(page.rects, page.lines)
            if fills:
                page = page.filter(lambda item: item["object_type"] != "rect" or (
                    item["x0"], item["top"], item["x1"], item["bottom"]) not in fills)
            chars, images, drawn_tables = page.chars, page.images, page.find_tables()
            sides = missing_sides(drawn_tables, page.edges)
            if sides:
                drawn_tables = page.find_tables({"explicit_vertical_lines": sides})
            strokes = [*page.lines, *page.rects]
        except Exception:  # damaged, or packed in a way pdfplumber does not know
            chars, images, drawn_tables, strokes = [], [], None, []
        chars = second.missed(page, chars) or chars
        failed = drawn_tables is None and not chars
        chars, unreadable = mark_unreadable(chars)
        chars, slanted = split_off_slanted(without_doubles(chars))
        words = extract_words(chars, x_tolerance_ratio=0.15, return_chars=True)
        upright = without_fifth_lines(without_line_numbers([w for w in words if w["upright"]], margins))
        tables, in_tables = self._extract_tables(page.page_number, drawn_tables or [], upright, chars, strokes,
                                                 float(page.height), before)
        regions = reading_regions([w for w in upright if id(w) not in in_tables])
        lines = [region_lines(region, number) for region in regions]
        for region in lines:
            mark_underlined(region, strokes)
        in_cells = [table.pop("cells", []) for table in tables]
        sideways = [c for c in chars if not c["upright"] and not any(
            box[0] <= (c["x0"] + c["x1"]) / 2 < box[2] and box[1] <= (c["top"] + c["bottom"]) / 2 < box[3]
            for boxes in in_cells for box in boxes)]
        rotated = [w["text"] for turned in turned_upright(sideways)
                   for w in extract_words(turned, x_tolerance_ratio=0.15)]
        return {
            "lines": lines,
            "tables": tables,
            "rotated": " ".join([*rotated, slanted]).strip(),
            "height": float(page.height),
            "unreadable": unreadable / max(len(chars), 1),
            "sizes_in_tables": Counter(round(w["chars"][0]["size"] * 2) / 2 for w in upright if id(w) in in_tables
                                       for _ in w["text"]),
            "words": len(words),
            "images": len(images),
            "failed": failed,
        }

    @staticmethod
    def _columns_at_end(page: dict[str, Any]) -> Optional[Spans]:
        """Where the columns stand of a table that may go on on the next page."""
        last = max(page["tables"], key=lambda table: table["bbox"][3], default=None)
        if last is None or "spans" not in last:
            return None
        below = [line for region in page["lines"] for line in region if line.top > last["bbox"][3]]
        return None if any(line.top < 0.85 * page["height"] for line in below) else last["spans"]

    @staticmethod
    def _turned(page: Any) -> Any:
        """The page the way it is read. A wide table is often printed sideways."""
        turn = reading_direction(page.chars)
        if not turn:
            return page
        source = copy.copy(page.page_obj)
        source.rotate = (page.rotation + turn) % 360
        source.attrs = {**source.attrs, "Rotate": source.rotate}
        return type(page)(page.pdf, source, page.page_number, page.initial_doctop)

    def _extract_tables(self, number: int, drawn: list[Any], words: list[dict[str, Any]],
                        chars: list[dict[str, Any]], strokes: list[dict[str, Any]],
                        height: float, before: Optional[Spans]) -> tuple[list[dict[str, Any]], set[int]]:
        """Tables with and without drawn borders, and which words are in them.

        Words inside a table area but outside every cell stay in the text.
        """
        tables: list[dict[str, Any]] = []
        used: set[int] = set()
        drawn = without_stripes(drawn, words)
        # A frame around the names alone does not make them a table of their own.
        grids = [t.bbox for t in drawn if len(t.rows) > 1 and len(t.rows[0].cells) > 1]
        for table in named_tables([w for w in words if id(w) not in used and not any(
                b[0] <= (w["x0"] + w["x1"]) / 2 <= b[2] and b[1] <= (w["top"] + w["bottom"]) / 2 <= b[3] for b in grids)],
                                  strokes, height, before):
            used.update(id(word) for word in table.pop("words"))
            table["rows"] = [TableRow(row, number) for row in table["rows"]]
            tables.append(table)
            top, bottom = table["bbox"][1::2]
            drawn = [t for t in drawn if len(t.rows) > 1 or t.bbox[3] < top or t.bbox[1] > bottom]
        for table in drawn:
            places = [cell for row in table.rows for cell in row.cells]
            if places.count(None) > 0.8 * len(places):
                continue  # a chart or a drawing whose lines happen to cross
            if is_running_text(table, words):
                continue
            texts = [[_LEADERS.sub(" ", cell) if type(cell) is str else cell for cell in row]
                     for row in self._cell_texts(table, chars)]
            above = tables[-1] if tables else None
            if len(texts) == len(table.rows):
                # The totals below a table have a name like the rows above them.
                goes_on = above is not None and above.get("named") and above["columns"] == len(texts[0]) + 1
                names = row_names(table, [w for w in words if id(w) not in used], 1 if goes_on else 4)
                if names:
                    texts = [[" ".join(w["text"] for w in names.get(i, [])), *row] for i, row in enumerate(texts)]
                    used.update(id(word) for row_words in names.values() for word in row_words)
            rows = [TableRow(row, number) for row in texts if any(row)]
            columns = max((len(row) for row in rows), default=0)
            if columns < 2:
                continue  # a frame around text, not a table
            if len(rows) == 1 and re.fullmatch(r"\d{1,3}[.)]", rows[0][0]) and sum(map(bool, rows[0])) == 2:
                continue  # an item of a numbered list with a coloured background
            for word in words:
                x, y = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
                if any(c[0] <= x <= c[2] and c[1] <= y <= c[3] for c in table.cells):
                    used.add(id(word))
            if above and self._goes_below(above, table, rows):
                above["rows"] += rows
                above["cells"] += table.cells
                above["bbox"] = (*above["bbox"][:3], table.bbox[3])
                continue
            tables.append({"bbox": tuple(table.bbox), "rows": rows, "columns": columns, "cells": table.cells,
                           "named": len(table.rows[0].cells) < columns})
        for find in (label_lists, open_tables):
            for table in find([w for w in words if id(w) not in used]):
                used.update(id(word) for word in table.pop("words"))
                table["rows"] = [TableRow(row, number) for row in table["rows"]]
                tables.append(table)
        for table in tables:
            self._add_names_above(table, number, words, used)
        return tables, used

    @staticmethod
    def _add_names_above(table: dict[str, Any], number: int, words: list[dict[str, Any]], used: set[int]) -> None:
        """Take in the column names that stand above a table without any."""
        x0, top, x1, bottom = table["bbox"]
        if table.get("header_rows") or table.get("form"):
            return
        if "cells" in table:
            starts = sorted({cell[0] for cell in table["cells"]})
            if table["named"]:
                starts.insert(0, x0 - 1000)
        else:
            starts = table.get("starts", [])
        if len(starts) != table["columns"]:
            return
        # Where the texts stand, as a drawn column may be much wider than they are.
        columns = []
        for start, end in zip(starts, [*starts[1:], x1 + 1]):
            inside = [w for w in words if top - 1 <= (w["top"] + w["bottom"]) / 2 <= bottom + 1
                      and start - 1 <= (w["x0"] + w["x1"]) / 2 < end - 1]
            columns.append((min((w["x0"] for w in inside), default=start), max((w["x1"] for w in inside), default=start)))
        free = [w for w in words if id(w) not in used]
        names, title, taken = names_above(table["rows"], columns, top, free)
        if names:
            table["rows"] = [*(TableRow(row, number) for row in [*names, *title]), *table["rows"]]
            table["header_rows"] = len(names)
            table["bbox"] = (x0, min(w["top"] for w in taken), x1, bottom)
            used.update(id(w) for w in taken)

    @staticmethod
    def _goes_below(above: dict[str, Any], table: Any, rows: list[TableRow]) -> bool:
        """Whether a drawn table is the last part of the one above, often a
        row of totals, set apart by a little space."""
        if "cells" not in above or above["columns"] != len(rows[0]):
            return False
        height = max(cell[3] - cell[1] for cell in table.rows[0].cells if cell)
        edges = [sorted({round(x) for c in cells for x in (c[0], c[2])}) for cells in (above["cells"], table.cells)]
        values = [is_value(cell) for cell in rows[0][1:] if cell]
        return 0 <= table.bbox[1] - above["bbox"][3] < 1.5 * height \
            and len(edges[0]) == len(edges[1]) and all(abs(a - b) <= 2 for a, b in zip(*edges)) \
            and bool(values) and all(values)

    @staticmethod
    def _cell_texts(table: Any, chars: list[dict[str, Any]]) -> list[list[str]]:
        """Cell texts by row and column. A place covered by a merged cell gets
        the text of the cell that is drawn over it, and of no other."""
        def inside(box: tuple[float, float, float, float], chars: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [c for c in chars if box[0] <= (c["x0"] + c["x1"]) / 2 < box[2]
                    and box[1] <= (c["top"] + c["bottom"]) / 2 < box[3]]

        columns = len(table.rows[0].cells) if table.rows else 0
        edges = [
            [row.cells[i] for row in table.rows if i < len(row.cells) and row.cells[i]]
            for i in range(columns)
        ]
        lefts: list[Any] = [min((c[0] for c in cells), default=None) for cells in edges]
        text_of: dict[Any, str] = {}
        parted: dict[int, list[list[str]]] = {}
        for number, row in enumerate(table.rows):
            in_row = inside(row.bbox, chars)
            by_column: list[list[dict[str, Any]]] = [[] for _ in range(columns)]
            split = False
            for index, cell in enumerate(row.cells):
                if cell is None:
                    continue
                own = inside(cell, in_row)
                words = extract_words([c for c in own if c["upright"]], x_tolerance_ratio=0.15, return_chars=True)
                covered = [i for i in range(index + 1, columns) if row.cells[i] is None
                           and lefts[i] is not None and cell[0] + 1 < lefts[i] < cell[2] - 1]
                parts = split_cell(words, [lefts[i] for i in covered]) if len(covered) > 1 else None
                split = split or parts is not None
                for i, part in zip([index, *covered], parts or [words]):
                    by_column[i] = part
                text_of[cell] = PdfParser._cell_text(cell, own)
            records = stacked_records(by_column)
            if records is None and split:
                records = [[" ".join(line.text for line in region_lines(part, 0)) if part else ""
                            for part in by_column]]
            if records is not None:
                parted[number] = records

        rows = []
        for number, row in enumerate(table.rows):
            if number in parted:
                rows += parted[number]
                continue
            # Cells merged over several rows would put the middle in a lower row.
            y = (row.bbox[1] + min(cell[3] for cell in row.cells if cell)) / 2
            out: list[str] = []
            for index, cell in enumerate(row.cells):
                if cell is not None:
                    out.append(text_of[cell])
                    continue
                x = lefts[index] + 1 if lefts[index] is not None else None
                over = next((c for c in text_of
                             if x is not None and c[0] <= x <= c[2] and c[1] <= y <= c[3]), None)
                if over is None:
                    out.append("")
                else:
                    beside = over in row.cells
                    out.append(MergedCell(text_of[over]) if beside else repeat_below(text_of[over]))
            if not any(out) or any(text_of[cell] for cell in row.cells if cell):
                rows.append(out)  # and not a row that only repeats the cells above it
        return rows

    @staticmethod
    def _cell_text(cell: tuple[float, float, float, float], chars: list[dict[str, Any]]) -> str:
        joined = ""
        spare = cell[2] - cell[0] - max((c["x1"] for c in chars), default=0) + min(
            (c["x0"] for c in chars), default=0)
        digit = max((c["x1"] - c["x0"] for c in chars if c["text"].isdigit()), default=0)
        level = [c for c in chars if c["upright"]]
        for line in extract_text(level, x_tolerance_ratio=0.15).splitlines():
            line = reading_order(line)
            joined = join_in_cell(joined, line, spare, digit) if joined else line
        for turned in turned_upright([c for c in chars if not c["upright"]]):
            joined = " ".join([joined, extract_text(turned, x_tolerance_ratio=0.15)])
        return " ".join(joined.split())

    @staticmethod
    def _warn_about_missing_text(pages: list[dict[str, Any]]) -> None:
        def listed(numbers: list[int]) -> str:
            shown = ", ".join(str(n) for n in numbers[:10])
            return f"{shown} and {len(numbers) - 10} more" if len(numbers) > 10 else shown

        failed = [n for n, p in enumerate(pages, 1) if p["failed"]]
        if failed:
            warnings.warn(
                f"Page(s) {listed(failed)} of {len(pages)} could not be read and are missing from the "
                "chunks. The file may be damaged.", UserWarning, stacklevel=5)
        scanned = [n for n, p in enumerate(pages, 1) if not p["words"] and p["images"]]
        if scanned:
            warnings.warn(
                f"No text on page(s) {listed(scanned)} of {len(pages)}: they look scanned and are "
                "missing from the chunks. Run OCR on the file first, for example with ocrmypdf.",
                UserWarning, stacklevel=5)
        garbled = [n for n, p in enumerate(pages, 1) if p["unreadable"] > 0.3]
        if garbled:
            warnings.warn(
                f"The text on page(s) {listed(garbled)} cannot be decoded because the PDF does not say "
                "which letters its fonts draw. OCR usually helps.",
                UserWarning, stacklevel=5)

    # ------------------------------------------------------------------
    # All pages together
    # ------------------------------------------------------------------

    def _join_pages(self, pages: list[dict[str, Any]]) -> list[_Item]:
        """Paragraphs and tables of the whole document in reading order, with
        page furniture removed and what page breaks cut in two put together."""
        self._drop_repeated_lines(pages)
        all_lines = [line for page in pages for region in page["lines"] for line in region]
        in_tables: Counter[float] = Counter()
        for page in pages:
            in_tables.update(page["sizes_in_tables"])
        self._body_size = body_size(all_lines, in_tables)
        leading = usual_leading(all_lines)
        vocabulary = words_of(all_lines)
        self._keep_hyphens = rarely_hyphenates(all_lines)

        items: list[_Item] = []
        sideways: set[str] = set()
        for page in pages:
            page_items: list[_Item] = []
            for region in page["lines"]:
                paragraphs: list[Paragraph] = []
                for line in region:
                    starts_item = self._starts_item(paragraphs[-1] if paragraphs else None, line)
                    if paragraphs and same_paragraph(paragraphs[-1], line, starts_item, leading):
                        paragraphs[-1].lines.append(line)
                        paragraphs[-1].text = join_lines(
                            paragraphs[-1].text, line.text, vocabulary, self._keep_hyphens)
                    else:
                        paragraphs.append(Paragraph([line], line.text))
                for paragraph in paragraphs:
                    self._append_paragraph(page_items or items, paragraph, vocabulary, page_items)
            for table in page["tables"]:
                self._insert_table(page_items, table)
            if items and page_items:
                self._continue_table(items, page_items)
            items += page_items
            if page["rotated"] and page["rotated"] not in sideways:
                sideways.add(page["rotated"])  # a watermark is on every page
                items.append(Paragraph([], page["rotated"]))
        return items

    def _append_paragraph(self, before: list[_Item], paragraph: Paragraph,
                          vocabulary: frozenset[str], target: list[_Item]) -> None:
        """Add a paragraph, or glue it to the one a column or page break cut."""
        if self._detect_line_marker(paragraph.text) is None:
            # Footnotes at the bottom of the page may stand in between.
            for item in reversed(before[-6:]):
                if not isinstance(item, Paragraph):
                    break
                if not item.lines:
                    continue
                if item.size < 0.9 * self._body_size < paragraph.size:
                    continue
                if item.lines[-1].page != paragraph.lines[0].page or before is not target \
                        or item.lines[-1].column_right != paragraph.lines[0].column_right:
                    if goes_on(item, paragraph):
                        item.text = join_lines(item.text, paragraph.text, vocabulary, self._keep_hyphens)
                        item.lines = [*item.lines, *paragraph.lines]
                        return
                break
        target.append(paragraph)

    @staticmethod
    def _insert_table(items: list[_Item], table: dict[str, Any]) -> None:
        """Put a table between the paragraphs above and below it."""
        x0, top, x1, bottom = table["bbox"]
        for index, item in enumerate(items):
            if isinstance(item, Paragraph) and item.lines:
                left = min(line.x0 for line in item.lines)
                right = max(line.x1 for line in item.lines)
                position = item.top
                beside = min(right, x1) - max(left, x0) <= 0 and position < bottom
            elif isinstance(item, dict):
                beside, position = False, item["bbox"][1]
            else:
                continue
            if position >= top - 2 and not beside:
                items.insert(index, table)
                return
        items.append(table)

    @staticmethod
    def _continue_table(items: list[_Item], page_items: list[_Item]) -> None:
        """Append the rows of a table that goes on from the previous page.

        Otherwise its first row there would be taken for the column names and
        every other row would be described with the wrong labels.
        """
        above = next((item for item in reversed(items) if isinstance(item, dict)
                      or item.lines and not item.lines[0].repeated), None)  # a footer may stand in between
        rest = None  # of the row that the page break cut
        between = next((i for i, item in enumerate(page_items) if isinstance(item, dict)), len(page_items))
        if isinstance(above, dict) and "starts" in above and between:
            texts = [item for item in page_items[:between] if isinstance(item, Paragraph)]
            rest = rest_of_row([line for item in texts for line in item.lines], above["starts"])
            if rest is not None and between == len(page_items) and (
                    sum(map(bool, rest)) > 1 or "".join(rest)[0].islower()):
                PdfParser._complete_row(above, rest)  # the table ends with this row
                page_items.clear()
                return
        if rest is None and between or between == len(page_items):
            return
        below = page_items[between]
        if not isinstance(above, dict) or not isinstance(below, dict):
            return
        if above["columns"] != below["columns"] or ("starts" in above) != ("starts" in below):
            return
        if "starts" in above:
            same_place = all(abs(a - b) < 15 for a, b in zip(above["starts"], below["starts"]))
        else:
            same_place = all(abs(above["bbox"][i] - below["bbox"][i]) < 5 for i in (0, 2))
        if not same_place:
            return
        if rest is not None:
            PdfParser._complete_row(above, rest)
            del page_items[:between]
        rows = below["rows"]
        names = below.get("header_rows", 0)
        if "spans" in above and "spans" in below and names and below["rows"][:names] != above["rows"][:names]:
            return  # it has names of its own
        names = names or 1
        if rows and rows[:names] == above["rows"][:names]:
            rows = rows[names:]  # the header, repeated on the new page
        if rows and not rows[0][0]:
            # A row cut by the page break: only the unfinished cells go on.
            cut = above["rows"][-1]
            others = [*above["rows"], *rows[1:]]
            named = (len(others) > 3 or "spans" in below and not below["header_rows"]) and all(row[0] for row in others)
            if named or all(not cell or cell[:1].islower() for cell in rows[0]):
                above["rows"][-1] = TableRow([f"{a} {b}".strip() for a, b in zip(cut, rows[0])], cut.page)
                rows = rows[1:]
        above["rows"] = above["rows"] + rows
        page_items.pop(0)

    @staticmethod
    def _complete_row(table: dict[str, Any], rest: list[str]) -> None:
        cut = table["rows"][-1]
        table["rows"][-1] = TableRow([join_lines(a, b) if a and b else a or b for a, b in zip(cut, rest)], cut.page)

    def _drop_repeated_lines(self, pages: list[dict[str, Any]]) -> None:
        """Remove running headers and footers.

        A line at the same height near the top or bottom of at least three pages
        (or of both, when there are two) is page furniture. Its first occurrence
        stays, because it may be the only place that names the document. Page
        numbers and the lines of a table of contents go entirely.
        """
        def place(line: Line, height: float) -> tuple[str, int] | None:
            if 0.12 * height < line.top and line.bottom < 0.88 * height:
                return None
            return re.sub(r"\[?\d+\]?", "#", line.text), round(line.top / 4)

        def counts_pages(number: str, before: str, steps: int) -> bool:
            now, then = _PAGE_COUNT.fullmatch(number), _PAGE_COUNT.fullmatch(before)
            return now is not None and then is not None and int(now[1]) - int(then[1]) == steps

        def seen(counts: Counter[tuple[str, int]], key: tuple[str, int]) -> int:
            return counts[key] + max(counts[(key[0], key[1] - 1)], counts[(key[0], key[1] + 1)])

        counts: Counter[tuple[str, int]] = Counter()
        for page in pages:
            keys = {place(line, page["height"]) for region in page["lines"] for line in region}
            counts.update(key for key in keys if key is not None)

        needed = 2 if len(pages) == 2 else 3
        met: dict[str, list[str]] = {}  # and the numbers in it the last time
        met_on: dict[str, int] = {}
        for page_number, page in enumerate(pages):
            here: dict[str, list[str]] = {}
            contents = sum(1 for region in page["lines"] for line in region
                           if _CONTENTS_LINE.search(line.text)) >= 3
            for region in page["lines"]:
                for line in list(region):
                    key = place(line, page["height"])
                    numbers = re.findall(r"\S*\d\S*", line.text)
                    if key is not None:
                        here.setdefault(key[0], numbers)
                        # In a header only the page number changes. Another number
                        # that does, such as that of the next invoice, is content.
                        steps = page_number - met_on.get(key[0], page_number)
                        if any(a != b and not counts_pages(a, b, steps)
                               for a, b in zip(numbers, met.get(key[0], numbers))):
                            continue
                    if key is not None and seen(counts, key) >= needed:
                        if key[0] not in met and not PAGE_NUMBER.match(line.text):
                            met[key[0]] = numbers
                            line.repeated = "header" if line.top < page["height"] / 2 else "footer"
                            continue
                        region.remove(line)
                    elif contents and _CONTENTS_LINE.search(line.text):
                        region.remove(line)
            met = {**met, **here}
            met_on.update(dict.fromkeys(here, page_number))
            page["lines"] = [region for region in page["lines"] if region]

    # ------------------------------------------------------------------
    # From paragraphs to elements
    # ------------------------------------------------------------------

    def _to_elements(self, items: list[_Item]) -> list[dict[str, Any]]:
        paragraphs = [item for item in items if isinstance(item, Paragraph) and item.lines]
        levels = self._heading_levels(paragraphs)
        tiers = self._compute_indent_tiers([{"text": p.text, "x": p.x0} for p in paragraphs])

        elements: list[dict[str, Any]] = []
        level = 0
        for item in items:
            if isinstance(item, dict):
                elements.append({
                    **table_element(without_empty_columns(item["rows"]), level, item.get("header_rows", 0),
                                    item.get("form", False)),
                    "page": item["rows"][0].page,
                })
            if isinstance(item, dict):
                continue
            page = {"page": item.lines[0].page + 1} if item.lines else {}
            if item.lines and self._is_heading(item):
                level = levels[self._heading_rank(item)]
                elements.append({"type": "heading", "level": level, "content": item.text, **page})
            elif item.lines and self._detect_line_marker(item.text) is not None:
                numbered = NUMBERED_ITEM_RE.match(item.text)
                elements.append({
                    "type": "list_item",
                    "level": self._indent_level(item.x0, tiers),
                    "content": self._detect_line_marker(item.text),
                    # All items share one id, so numbers and bullets nest.
                    "num_id": -1,
                    "label": numbered.group(1) if numbered else None,
                    **page,
                })
            else:
                elements.append({"type": "paragraph", "level": level, "content": item.text, **page})
        return elements

    def _is_heading(self, paragraph: Paragraph) -> bool:
        """Large text, or a short bold line that does not read like a sentence."""
        text = paragraph.text.strip()
        if not text or len(text) > self.MAX_HEADING_LENGTH or BULLET_ITEM_RE.match(text) \
                or not any(char.isalpha() for char in text) or _ADDRESS.search(text) or has_amount(text):
            return False  # "Total due 1,450.00" is not a heading either
        if paragraph.size > self._body_size * self.HEADING_SIZE_RATIO:
            return True
        return paragraph.bold and paragraph.size > 0.9 * self._body_size \
            and not text.endswith((".", "!", "?", ":", ";", ","))

    @staticmethod
    def _heading_rank(paragraph: Paragraph) -> tuple[float, bool, int]:
        """Larger first, then underlined, then "2" before "2.3" at the same size."""
        number = _SECTION_NUMBER.match(paragraph.text)
        depth = number.group(1).count(".") + 1 if number else 1
        return -paragraph.size, not paragraph.underlined, depth

    def _heading_levels(self, paragraphs: list[Paragraph]) -> dict[tuple[float, bool, int], int]:
        ranks = sorted({self._heading_rank(p) for p in paragraphs if self._is_heading(p)})
        return {rank: min(index + 1, self.MAX_HEADING_LEVEL) for index, rank in enumerate(ranks)}

    def _starts_item(self, above: Optional[Paragraph], line: Line) -> bool:
        """Whether a line opens a list item, and does not just happen to begin
        with "3." or a dash in the middle of a sentence."""
        if self._detect_line_marker(line.text) is None:
            return False
        if above is None or not above.lines[-1].is_full or re.search(r"[.:;!?]$", above.text):
            return True
        before, here = NUMBERED_ITEM_RE.match(above.text), NUMBERED_ITEM_RE.match(line.text)
        if here:
            return before is not None and int(here.group(1)[:-1]) == int(before.group(1)[:-1]) + 1
        return BULLET_ITEM_RE.match(above.text) is not None and above.text[0] == line.text[0]

    def _detect_line_marker(self, text: str) -> Optional[str]:
        """Return the list-item content if the line starts with a list marker.

        Recognizes bullet characters and simple numbering (``1.`` / ``1)``),
        tolerating zero-width/non-breaking characters around the marker as
        emitted by common PDF exporters. Returns None for non-list lines.
        """
        for pattern in (BULLET_ITEM_RE, NUMBERED_ITEM_RE):
            match = pattern.match(text)
            if match:
                return match.group(match.lastindex or 1).strip()
        return None

    def _compute_indent_tiers(self, blocks: list[dict[str, Any]]) -> list[float]:
        """Cluster the x-positions of list-marker lines into indentation tiers.

        The sorted tier index is the 0-indexed nesting level of a list item.
        """
        xs = sorted({round(block.get('x', 0), 1) for block in blocks
                     if self._detect_line_marker(block.get('text', ''))})
        tiers: list[float] = []
        for x in xs:
            if not tiers or x - tiers[-1] > 3.0:
                tiers.append(x)
        return tiers

    @staticmethod
    def _indent_level(x: float, indent_tiers: Optional[list[float]]) -> int:
        """Map an x-position to its nearest indentation tier index (list level)."""
        if not indent_tiers:
            return 0
        return min(range(len(indent_tiers)), key=lambda i: abs(indent_tiers[i] - x))
