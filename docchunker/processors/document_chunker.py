from __future__ import annotations

from collections.abc import Iterator
from typing import Any, NamedTuple

from docchunker.models.chunk import Chunk
from docchunker.processors.tables import MergedCell, is_group
from docchunker.utils.text_utils import shorten, split_text


class _Element(NamedTuple):
    """A list item or a table row."""

    text: str
    #: What it was cut into when it does not fit in a chunk of its own.
    pieces: list[str]
    page: int | None
    #: Name of the group of rows it belongs to, written above them.
    group: str = ""


class _Piece(NamedTuple):
    """The content of a chunk, before its headings are written above it."""

    headings: list[str]
    content: str
    node_type: str
    page: int | None
    lead_in: str
    extra: dict[str, Any]

    @property
    def is_text(self) -> bool:
        return self.node_type in ("paragraph", "paragraph_group")


class _Output:
    """Collects the chunks of one document."""

    def __init__(self, document_id: str, source_format: str, chunk_size: int, min_chunk_size: int):
        self._pieces: list[_Piece] = []
        self._document_id = document_id
        self._source_format = source_format
        self._chunk_size = chunk_size
        self._min_chunk_size = min_chunk_size

    def add(self, headings: list[str], content: str, node_type: str, page: int | None,
            lead_in: str = "", **extra: Any) -> None:
        self._pieces.append(_Piece(list(headings), content, node_type, page, lead_in, extra))

    def chunks(self) -> list[Chunk]:
        return [self._chunk(piece) for piece in self._without_scraps()]

    def _chunk(self, piece: _Piece) -> Chunk:
        text = heading_prefix(piece.headings, self._chunk_size) + piece.content
        page = {"page": piece.page} if piece.page is not None else {}
        return Chunk(text=text, metadata={
            "document_id": self._document_id,
            "source_type": self._source_format,
            "node_type": piece.node_type,
            "headings": piece.headings,
            "num_chars": len(text),
            **piece.extra,
            **page,
        })

    def _without_scraps(self) -> list[_Piece]:
        """Puts very short pieces together with what stands next to them.

        A line under a table, or the last item of a long list, says little in a
        chunk of its own. It joins its neighbour under the same heading when
        the two fit in one chunk. A short table or list says enough: it does
        not join a long paragraph.
        """
        pieces: list[_Piece] = []
        for index, piece in enumerate(self._pieces):
            following = self._pieces[index + 1] if index + 1 < len(self._pieces) else None
            joined = self._join(pieces[-1], piece) if pieces else None
            # A short line above a table or list belongs to that. Between two of
            # them a title does, and a note that ends in a full stop does not.
            goes_up = pieces and self._is_short(pieces[-1]) and (
                pieces[-1].is_text or piece.content.rstrip().endswith("."))
            if joined is not None and not goes_up and following is not None \
                    and piece.is_text and not following.is_text and self._join(piece, following) is not None:
                joined = None
            if joined is None:
                pieces.append(piece)
            else:
                pieces[-1] = joined
        # The name of a company above the title of a document answers nothing
        # alone. It goes under the title.
        if len(pieces) > 1 and pieces[0].is_text and not any(pieces[0].headings) and any(pieces[1].headings) \
                and len(pieces[0].content) <= DocumentChunker.MAX_SCRAP \
                and not pieces[0].content.rstrip().endswith((".", "!", "?", ":")):
            joined = self._join(pieces[0]._replace(headings=pieces[1].headings), pieces[1])
            if joined is not None:
                pieces[:2] = [joined]
        return pieces

    def _is_short(self, piece: _Piece) -> bool:
        return len(piece.content) < self._min_chunk_size

    def _join(self, first: _Piece, second: _Piece) -> _Piece | None:
        """Two pieces as one, or None when they should stay apart."""
        both_lists = first.node_type == second.node_type == "list_container"
        short_text = first.is_text and self._is_short(first) or second.is_text and self._is_short(second)
        short_list = both_lists and (self._is_short(first) or self._is_short(second))
        if first.headings != second.headings or not (short_text or short_list) \
                or first.extra.get("is_split") and second.extra.get("is_split") or second.extra.get("has_overlap"):
            return None
        content, separator = second.content, DocumentChunker.PARAGRAPH_SEPARATOR
        if both_lists and first.lead_in == second.lead_in:
            separator = "\n"
            content = content.removeprefix(second.lead_in + "\n") if second.lead_in else content
        content = first.content + separator + content
        if len(heading_prefix(first.headings, self._chunk_size)) + len(content) > self._chunk_size:
            return None
        extra = {**second.extra, **first.extra}
        if second.extra.get("is_split"):
            extra.update(second.extra)
        if first.is_text and second.is_text:
            node_type = "paragraph_group"
            extra["num_merged_elements"] = sum(p.extra.get("num_merged_elements", 1) for p in (first, second))
        else:
            node_type = second.node_type if first.is_text else first.node_type
            extra.pop("num_merged_elements", None)
        return _Piece(first.headings, content, node_type, first.page if first.page is not None else second.page,
                      first.lead_in, extra)


def heading_prefix(headings: list[str], chunk_size: int) -> str:
    """The headings above a chunk, as they appear at its top.

    They take half of a chunk at most: long ones are shortened, and when even
    that is too much only the nearest stay. The metadata always has them whole.
    """
    named = [(f"H{i + 1}: ", " ".join(text.split())) for i, text in enumerate(headings) if text.strip()]
    end = "\n---\n"
    limit = chunk_size // 2
    while named:
        prefix = "\n".join(label + text for label, text in named) + end
        if len(prefix) <= limit:
            return prefix
        share = (limit - len(end)) // len(named) - 5  # for "H1: " and the line break
        if share >= 12:
            return "\n".join(label + shorten(text, share) for label, text in named) + end
        named = named[1:]
    return ""


class DocumentChunker:
    """
    Consolidates hierarchical document elements into context-aware text chunks.

    This chunker works with hierarchical document structures produced by any parser
    that outputs the standardized format (DOCX, PDF, etc.). Everything in that
    structure ends up in a chunk, and what a reader needs to understand a piece
    travels with it: headings, table headers, parent list items and the line that
    introduces a list or table.
    """

    PARAGRAPH_SEPARATOR = "\n\n"
    #: A line that introduces a list or table is repeated in each of its chunks
    #: unless it takes more than this share of the chunk.
    MAX_LEAD_IN_SHARE = 1 / 3
    #: Text above the first heading that is not longer, and no sentence, goes
    #: under that heading.
    MAX_SCRAP = 120

    def __init__(self, chunk_size: int = 1000, num_overlapping_elements: int = 0, min_chunk_size: int | None = None):
        if chunk_size < 1:
            raise ValueError(f"chunk_size must be at least 1 character, got {chunk_size}")
        if num_overlapping_elements < 0:
            raise ValueError(f"num_overlapping_elements cannot be negative, got {num_overlapping_elements}")
        self.chunk_size = chunk_size
        self.num_overlapping_elements = num_overlapping_elements
        # Paragraph chunks smaller than this are merged with adjacent paragraphs
        # sharing the same heading context (while staying within chunk_size).
        self.min_chunk_size = min_chunk_size if min_chunk_size is not None else max(1, chunk_size // 4)
        if self.min_chunk_size > chunk_size:
            raise ValueError(f"min_chunk_size ({min_chunk_size}) cannot be larger than chunk_size ({chunk_size})")

    def apply(self, elements: list[dict[str, Any]], document_id: str, source_format: str = "docx") -> list[Chunk]:
        """
        Apply chunking logic to hierarchical document elements.

        Args:
            elements: Hierarchical document structure from any parser
            document_id: Identifier for the source document
            source_format: Format of the source document (docx, pdf, etc.)
        """
        output = _Output(document_id, source_format, self.chunk_size, self.min_chunk_size)
        self._walk(elements, [], output)
        return output.chunks()

    def _room(self, headings: list[str]) -> int:
        """Characters left for content once the headings are in the chunk."""
        return max(self.chunk_size - len(heading_prefix(headings, self.chunk_size)), 1)

    def _walk(self, nodes: list[dict[str, Any]], headings: list[str], output: _Output) -> None:
        paragraphs: list[tuple[str, int | None]] = []

        for position, node in enumerate(nodes):
            node_type = node.get('type')

            if node_type == 'paragraph' or (node_type == 'heading' and not node.get('children')):
                # A heading with nothing under it ("Chapter II - Repealed") is
                # text like any other. It must not disappear.
                text = node.get('content', '')
                if text.strip():
                    paragraphs.append((text, node.get('page')))
                continue

            lead_in = ""
            if node_type in ('list_container', 'table') and position:
                lead_in = self._take_lead_in(nodes[position - 1], paragraphs, headings)

            # Any other node breaks the run of consecutive paragraphs.
            self._add_paragraphs(paragraphs, headings, output)
            paragraphs = []

            if node_type == 'heading':
                level = node.get('level', 1)
                below = (headings + [""] * level)[:level - 1] + [node.get('content', '')]
                self._walk(node['children'], below, output)
            elif node_type == 'list_container':
                self._add_list(node, headings, lead_in, output)
            elif node_type == 'table':
                self._add_table(node, headings, lead_in, output)

        self._add_paragraphs(paragraphs, headings, output)

    def _take_lead_in(self, previous: dict[str, Any], paragraphs: list[tuple[str, int | None]],
                      headings: list[str]) -> str:
        """The line just above a list or table that introduces it, if any.

        "This policy does not cover:" changes the meaning of the list below, so
        the list must not be separated from it.
        """
        limit = self._room(headings) * self.MAX_LEAD_IN_SHARE
        if previous.get('type') == 'list_container':
            # "4.1 The times to answer are:" and then a table.
            last = list(self._lines(previous))[-1][0].strip()
            return last if last.endswith(':') and len(last) <= limit else ""
        if not paragraphs or previous.get('type') != 'paragraph':
            return ""
        text = paragraphs[-1][0].strip()
        if text.endswith(':') and len(text) <= limit:
            paragraphs.pop()
            return text
        return ""

    # ------------------------------------------------------------------
    # Paragraphs
    # ------------------------------------------------------------------

    def _add_paragraphs(self, paragraphs: list[tuple[str, int | None]], headings: list[str],
                        output: _Output) -> None:
        """
        Adds consecutive paragraphs (same heading context) as chunks.

        - A paragraph that would exceed chunk_size on its own is split at
          sentence boundaries into multiple chunks.
        - Consecutive paragraphs are merged while the current group is smaller
          than min_chunk_size and the combined chunk stays within chunk_size.
        """
        room = self._room(headings)
        prefix_size = len(heading_prefix(headings, self.chunk_size))
        group: list[str] = []
        first_page: int | None = None
        size = 0

        def add_group() -> None:
            nonlocal group, size
            if len(group) == 1:
                output.add(headings, group[0], "paragraph", first_page)
            elif group:
                output.add(headings, self.PARAGRAPH_SEPARATOR.join(group), "paragraph_group", first_page,
                           num_merged_elements=len(group))
            group, size = [], 0

        for text, page in paragraphs:
            if len(text) > room:
                add_group()
                pieces = split_text(text, room)
                for index, piece in enumerate(pieces):
                    output.add(headings, piece, "paragraph", page,
                               is_split=True, split_index=index, split_total=len(pieces))
                continue
            separator = len(self.PARAGRAPH_SEPARATOR) if group else 0
            if group and (prefix_size + size >= self.min_chunk_size or size + separator + len(text) > room):
                add_group()
                separator = 0
            if not group:
                first_page = page
            group.append(text)
            size += separator + len(text)
        add_group()

    # ------------------------------------------------------------------
    # Lists and tables: sequences of elements that should stay whole
    # ------------------------------------------------------------------

    def _add_elements(self, elements: Iterator[_Element], headings: list[str],
                      lead_in: str, node_type: str, output: _Output) -> None:
        """
        Packs list items or table rows into chunks.

        The last elements of a chunk are repeated in the next one when overlap
        is configured and they fit. The name of a group of table rows is
        repeated in every chunk that starts further down in the group.
        """
        room = self._elements_room(headings, lead_in)
        start = lead_in + "\n" if lead_in else ""
        current: list[_Element] = []
        carried = 0  # how many of ``current`` repeat the previous chunk
        first_page: int | None = None

        def joined(members: list[_Element]) -> str:
            group = members[0].group if members else ""
            return "\n".join([*([group] if group else []), *(element.text for element in members)])

        def add_current(following: _Element | None = None) -> None:
            members = list(current)
            if following is not None and following.group and members[-1:] \
                    and members[-1].text == following.group and not members[-1].group:
                members.pop()  # the name of a group whose rows are all in the next chunk
            if len(members) > carried:
                output.add(headings, start + joined(members), node_type, first_page, lead_in,
                           has_overlap=carried > 0, overlap_elements=carried)

        for element in elements:
            if element.pieces:
                add_current(element)
                current, carried = [], 0
                above = element.group + "\n" if element.group else ""
                for index, piece in enumerate(element.pieces):
                    output.add(headings, start + above + piece, node_type, element.page, lead_in,
                               has_overlap=False, overlap_elements=0,
                               is_split=True, split_index=index, split_total=len(element.pieces))
                continue
            if current and len(joined([*current, element])) > room:
                add_current(element)
                wanted = self.num_overlapping_elements
                overlap = current[-wanted:] if wanted > 0 else []
                while overlap and len(joined([*overlap, element])) > room:
                    overlap = overlap[1:]
                current, carried = list(overlap), len(overlap)
            if len(current) == carried:
                first_page = element.page
            current.append(element)
        add_current()

    def _elements_room(self, headings: list[str], lead_in: str) -> int:
        return max(self._room(headings) - (len(lead_in) + 1 if lead_in else 0), 1)

    def _add_list(self, node: dict[str, Any], headings: list[str], lead_in: str, output: _Output) -> None:
        room = self._elements_room(headings, lead_in)

        def items() -> Iterator[_Element]:
            for item in node.get('children', []):
                lines = list(self._lines(item))
                text = "\n".join(line for line, _ in lines)
                if text.strip():
                    yield _Element(text, self._split_item(lines, room) if len(text) > room else [], item.get('page'))

        self._add_elements(items(), headings, lead_in, "list_container", output)

    def _split_item(self, lines: list[tuple[str, tuple[str, ...]]], room: int) -> list[str]:
        """
        Cuts a list item that is too long, usually because of what is nested
        under it. Every piece starts with the parent items of its first line, so
        "(b) theft" still says which clause it belongs to.
        """
        pieces: list[str] = []
        current: list[str] = []
        for line, parents in lines:
            if current and len("\n".join(current)) + 1 + len(line) <= room:
                current.append(line)
                continue
            context = self._parent_lines(parents, room)
            if current and current != context:
                pieces.append("\n".join(current))
            space = room - len("\n".join(context)) - 1 if context else room
            if len(line) <= space:
                current = [*context, line]
                continue
            indent = line[:len(line) - len(line.lstrip())]
            parts = [indent + part for part in split_text(line.strip(), max(space - len(indent), 1))]
            pieces += ["\n".join([*context, part]) for part in parts[:-1]]
            current = [*context, parts[-1]]
        if current:
            pieces.append("\n".join(current))
        return pieces

    @staticmethod
    def _parent_lines(parents: tuple[str, ...], room: int) -> list[str]:
        """Parent items as context: whole when short, their beginning otherwise."""
        if not parents:
            return []
        limit = min(120, room // (2 * len(parents)) - 1)
        if limit < 12:  # very small chunks: only the nearest parent fits
            return DocumentChunker._parent_lines(parents[-1:], room) if len(parents) > 1 and room >= 26 else []
        context = []
        for parent in parents:
            indent = parent[:len(parent) - len(parent.lstrip())]
            context.append(indent + shorten(parent, max(1, limit - len(indent))))
        return context

    def _lines(self, node: dict[str, Any], indent_level: int = 0,
               parents: tuple[str, ...] = ()) -> Iterator[tuple[str, tuple[str, ...]]]:
        """A node and everything under it as indented lines, each with the
        lines of the list items it is nested under."""
        node_type = node.get('type', 'unknown')
        indent = "  " * indent_level
        content = node.get('content', '')
        text = ""

        if node_type == 'paragraph':
            text = content
        elif node_type == 'list_item':
            # The number as printed in the document. Without one it is a bullet.
            # An empty label means the marker is already part of the text.
            label = node.get('label')
            marker = "- " if label is None else f"{label} " if label else ""
            text = marker + content
        elif node_type == 'table':
            text = "Table:\n" + content
        elif node_type == 'heading':
            text = f"H{node.get('level', 0)}: {content}"

        if text.strip():
            text = indent + text.replace("\n", "\n" + indent)
            yield text, parents
        if node_type == 'list_item':
            parents = (*parents, text)
        below = indent_level + 1 if node_type in ('list_item', 'list_container') else indent_level
        for child in node.get('children') or []:
            yield from self._lines(child, below, parents)

    def _stringify_node_content(self, node: dict[str, Any], indent_level: int = 0) -> str:
        """A node and its children as text, without heading context."""
        return "\n".join(line for line, _ in self._lines(node, indent_level))

    def _add_table(self, node: dict[str, Any], headings: list[str], lead_in: str, output: _Output) -> None:
        """
        Turns a table into chunks by rows. Every cell carries its column header,
        so a row still makes sense when it is read without the rest.
        """
        header = node.get('header', [])
        rows = node.get('data_rows', [])
        title = node.get('title', '')
        if title:
            # Repeated with every part of the table, shortened when long.
            title = shorten(title, max(1, int(self._room(headings) * self.MAX_LEAD_IN_SHARE)))
            lead_in = f"{lead_in}\n{title}" if lead_in else title
        room = self._elements_room(headings, lead_in)

        text = "Table Header: " + " | ".join(header)
        if any(header) and rows and all(map(is_group, rows)) and len(text) < room // 2:
            # "No results" across all columns: no row says what they are.
            lead_in = f"{lead_in}\n{text}" if lead_in else text
            room = self._elements_room(headings, lead_in)
        elif any(header) and (not rows or max(map(len, header)) > room // 2):
            # Nothing but names, or names so long that rows show them shortened.
            pieces = self._split_row([("", cell) for cell in header], room) if len(text) > room else [text]
            for piece in pieces:
                output.add(headings, (lead_in + "\n" if lead_in else "") + piece, "table_header_only", node.get('page'), lead_in)
        if not rows:
            return

        def formatted() -> Iterator[_Element]:
            group = ""
            for row in rows:
                cells = self._format_cells(header, row)
                # A run of cells with neither name nor text is written once.
                cells = [cell for i, cell in enumerate(cells) if any(cell) or not i or any(cells[i - 1])]
                text = " | ".join(label + value for label, value in cells)
                page = getattr(row, 'page', None) or node.get('page')
                if is_group(row):
                    group = ""
                space = room - len(group) - 1 if group else room
                yield _Element(text, self._split_row(cells, space) if len(text) > space else [], page, group)
                if is_group(row) and len(text) <= room // 4:
                    group = text

        self._add_elements(formatted(), headings, lead_in, "table_rows", output)

    @staticmethod
    def _format_cells(header: list[str], row: list[str]) -> list[tuple[str, str]]:
        """Pairs each cell with its column label ("Price: "), empty when the
        table has no usable header for it."""
        if not all(isinstance(cell, str) for cell in row):
            raise ValueError("Row data must be a list of strings.")
        if len(header) != len(row):
            return [("", cell) for cell in row if not isinstance(cell, MergedCell)]
        if len(row) > 1 and all(isinstance(cell, MergedCell) for cell in row[1:]):
            return [("", row[0])]  # one cell across the whole row, a subtitle

        cells: list[tuple[list[str], str]] = []
        for name, cell in zip(header, row):
            if not isinstance(cell, MergedCell) or not cells:
                cells.append(([name], cell))
            elif len(cells) == 1:
                cells[0] = ([], cells[0][1])  # "Total" across the first columns names the row
            else:
                cells[-1][0].append(name)  # one value for several columns
        # One value for most of the table is a subtitle beside the number of its
        # group, and not a value of each column.
        labels = ("" if len(names) > max(3, len(row) / 2) else " / ".join(dict.fromkeys(filter(None, names)))
                  for names, _ in cells)
        return [(f"{label}: " if label else "", cell) for label, (_, cell) in zip(labels, cells)]

    @staticmethod
    def _split_row(cells: list[tuple[str, str]], room: int) -> list[str]:
        """
        Cuts a table row that is too long. Every piece starts with the first
        cell when that is short, since it usually names the row.
        """
        key = ""
        if len("".join(cells[0])) <= room // 4 and cells[0][1]:
            key = "".join(cells[0]) + " | "
            cells = cells[1:]
        space = max(room - len(key), 1)

        parts: list[str] = []
        for label, value in cells:
            if len(label) + len(value) <= space:
                parts.append(label + value)
                continue
            if len(label) > space // 2:
                label = shorten(label, space // 3) + " " if space >= 30 else ""
            parts += [label + piece for piece in split_text(value, space - len(label))]

        pieces: list[str] = []
        current = ""
        for part in parts:
            if current and len(current) + 3 + len(part) > space:
                pieces.append(key + current)
                current = part
            else:
                current = f"{current} | {part}" if current else part
        return [*pieces, key + current]
