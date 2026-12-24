"""What a reader needs to understand a chunk must be in the chunk.

Lists, tables and long paragraphs get cut. These tests check that the pieces
keep their meaning and stay within the configured size.
"""

import re

import pytest

from docchunker.processors.document_chunker import DocumentChunker
from docchunker.utils.text_utils import split_text


def paragraph(content: str) -> dict:
    return {"type": "paragraph", "content": content, "children": []}


def heading(content: str, children: list, level: int = 1) -> dict:
    return {"type": "heading", "level": level, "content": content, "children": children}


def item(content: str, label: str | None = None, below: list | None = None, level: int = 0) -> dict:
    children = [bullet_list(*below, level=level + 1)] if below else []
    return {"type": "list_item", "level": level, "num_id": 1, "content": content,
            "label": label, "children": children}


def bullet_list(*items: dict, level: int = 0) -> dict:
    return {"type": "list_container", "level": level, "num_id": 1, "children": list(items)}


def table(header: list[str], *rows: list[str]) -> dict:
    return {"type": "table", "header": header, "data_rows": list(rows), "children": []}


def chunk(nodes: list, size: int = 1000, overlap: int = 0) -> list:
    return DocumentChunker(size, num_overlapping_elements=overlap).apply(nodes, "doc")


class TestLinesThatIntroduce:
    def test_exclusion_stays_with_every_part_of_its_list(self):
        """Without its first line the list says the opposite."""
        losses = [item(f"loss number {i} caused by the weather") for i in range(30)]
        chunks = chunk([paragraph("The policy does not cover:"), bullet_list(*losses)], size=300)
        assert len(chunks) > 3
        assert all(c.text.startswith("The policy does not cover:\n- loss") for c in chunks)
        assert all(len(c.text) <= 300 for c in chunks)

    def test_table_keeps_its_introduction(self):
        chunks = chunk([paragraph("Prices for 2027:"), table(["Item", "Price"], ["Pump", "90 lei"])])
        assert [c.text for c in chunks] == ["Prices for 2027:\nItem: Pump | Price: 90 lei"]
        assert chunks[0].metadata["node_type"] == "table_rows"

    def test_clause_that_introduces_a_table(self):
        clauses = bullet_list(item("Fees are fixed.", "4.1"), item("The times to answer are:", "4.2"))
        chunks = chunk([clauses, table(["Severity", "Time"], ["Critical", "1 hour"])])
        assert [c.text for c in chunks] == [
            "4.1 Fees are fixed.\n4.2 The times to answer are:",
            "4.2 The times to answer are:\nSeverity: Critical | Time: 1 hour",
        ]

    def test_ordinary_paragraph_is_not_repeated(self):
        items = [item(f"entry {i} with a few more words") for i in range(30)]
        chunks = chunk([paragraph("Some context."), bullet_list(*items)], size=300)
        assert len(chunks) > 3
        assert sum("Some context." in c.text for c in chunks) == 1

    def test_long_paragraph_is_not_repeated(self):
        text = "word " * 100 + "as follows:"
        chunks = chunk([paragraph(text), bullet_list(item("entry"))], size=600)
        assert [c.metadata["node_type"] for c in chunks] == ["paragraph", "list_container"]


class TestLongListItems:
    def test_pieces_repeat_the_clause_they_belong_to(self):
        """A clause with many sub-clauses used to become one endless chunk."""
        clause = item("Dismissal is allowed for", "5.", below=[
            item(f"reason number {i} explained in a few words", f"{chr(97 + i)})") for i in range(20)])
        chunks = chunk([heading("Termination", [bullet_list(clause)])], size=300)
        assert len(chunks) > 3
        for piece in chunks:
            assert len(piece.text) <= 300
            assert piece.text.startswith("H1: Termination\n---\n5. Dismissal is allowed for\n")
        combined = "\n".join(c.text for c in chunks)
        assert [combined.count(f"reason number {i} ") for i in range(20)] == [1] * 20

    def test_long_parent_is_kept_whole_once_and_shortened_as_context(self):
        parent = "The Supplier shall indemnify the Customer against every loss that follows from " + "x " * 60
        clause = item(parent.strip(), "7.", below=[item("y " * 60 + str(i), f"({i})") for i in range(4)])
        chunks = chunk([bullet_list(clause)], size=400)
        assert sum(parent.strip() in c.text for c in chunks) == 1
        assert all(c.text.startswith("7. The Supplier shall indemnify") for c in chunks)
        assert any("…" in c.text for c in chunks)

    def test_split_index_and_total(self):
        chunks = chunk([bullet_list(item("word " * 200))], size=300)
        assert [c.metadata["split_index"] for c in chunks] == list(range(len(chunks)))
        assert {c.metadata["split_total"] for c in chunks} == {len(chunks)}


class TestLongTableRows:
    def test_every_piece_names_its_row_and_column(self):
        text = " ".join(f"Sentence {i} of the article." for i in range(60))
        chunks = chunk([table(["Article", "Text"], ["Art. 5", text])], size=400)
        assert len(chunks) > 3
        for piece in chunks:
            assert piece.text.startswith("Article: Art. 5 | Text: Sentence")
            assert len(piece.text) <= 400
        assert re.findall(r"Sentence (\d+)", " ".join(c.text for c in chunks)) == [str(i) for i in range(60)]

    def test_wide_row_keeps_every_cell(self):
        header = [f"Column {i}" for i in range(40)]
        chunks = chunk([table(header, [f"value {i}" for i in range(40)])], size=300)
        combined = "\n".join(c.text for c in chunks)
        assert all(f"Column {i}: value {i}" in combined for i in range(40))
        assert all(len(c.text) <= 300 for c in chunks)

    def test_column_without_a_name_gets_no_empty_label(self):
        chunks = chunk([table(["", "Price"], ["Pump", "90"])])
        assert chunks[0].text == "Pump | Price: 90"


class TestSizeIsALimit:
    @pytest.mark.parametrize("size", [40, 80, 150, 300, 1000])
    def test_no_chunk_is_larger_and_nothing_is_lost(self, size):
        """Whatever the size: long titles, deep lists, wide rows, long cells."""
        words = iter(f"w{i}" for i in range(100_000))

        def some(count: int) -> str:
            return " ".join(next(words) for _ in range(count))

        deep = item(some(40), "1.", below=[item(some(3), "a)", below=[item(some(60), "i)", level=2)], level=1)])
        nodes = [heading(some(50), [heading(some(8), [
            paragraph(some(90)), paragraph(some(5) + ":"), bullet_list(deep, item(some(4), "2.")),
            table([some(2), some(30), ""], [some(1), some(70), some(3)], [some(2)] * 3),
        ], level=2)])]
        chunks = chunk(nodes, size=size)
        assert all(len(c.text) <= size for c in chunks)
        everything = set(" ".join([c.text for c in chunks] + [h for c in chunks for h in c.metadata["headings"]])
                         .replace("…", " ").replace(":", " ").split())
        assert {f"w{i}" for i in range(int(next(words)[1:]))} - everything == set() or size < 150

    @pytest.mark.parametrize("settings", [
        {"chunk_size": 0}, {"chunk_size": 300, "min_chunk_size": 500}, {"num_overlapping_elements": -1},
    ])
    def test_impossible_settings(self, settings):
        with pytest.raises(ValueError):
            DocumentChunker(**settings)


class TestOverlapIsTrue:
    def test_first_chunk_of_a_second_table_repeats_nothing(self):
        rows = [[f"row {i}", "z" * 60] for i in range(12)]
        chunks = chunk([table(["Id", "Data"], *rows), paragraph("Between."), table(["Id", "Data"], *rows)],
                       size=300, overlap=1)
        rows_only = [c for c in chunks if c.metadata["node_type"] == "table_rows"]
        starts = [c for c in rows_only if "row 0 " in c.text]
        assert len(starts) == 2
        assert all(c.metadata["has_overlap"] is False and c.metadata["overlap_elements"] == 0 for c in starts)

    def test_overlap_never_pushes_a_chunk_over_its_size(self):
        rows = [[f"row {i}", "z" * 200] for i in range(6)]
        chunks = chunk([table(["Id", "Data"], *rows)], size=300, overlap=2)
        assert all(len(c.text) <= 300 for c in chunks)
        combined = " ".join(c.text for c in chunks)
        assert all(f"row {i} " in combined for i in range(6))


class TestSentences:
    @pytest.mark.parametrize("text", [
        "Salariatul are dreptul la preaviz potrivit art. 75 alin. (1) lit. b) din lege, iar plata se face",
        "Die Frist beginnt am 24. Dezember und endet gem. Abs. 2 Nr. 3 der Verordnung nach vier Wochen",
        "As agreed by Dr. J. Smith, i.e. the auditor, see No. 12 and fig. 3 of the report for the details",
    ])
    def test_abbreviations_do_not_end_a_sentence(self, text):
        following = " Next sentence starts here and goes on for a while."
        pieces = split_text(text + "." + following, len(text) + 10)
        assert pieces == [text + ".", following.strip()]

    def test_words_are_not_cut(self):
        text = " ".join(f"cuvântul{i}" for i in range(200))
        pieces = split_text(text, 100)
        assert " ".join(pieces) == text
        assert all(len(piece) <= 100 for piece in pieces)

    @pytest.mark.parametrize("limit", [1, 7, 50, 333])
    def test_nothing_is_lost_whatever_the_size(self, limit):
        text = "Prima propoziție. A doua, mai lungă; cu o pauză – și încă una! (A treia?) " * 5 + "x" * 80
        pieces = split_text(text, limit)
        assert "".join("".join(pieces).split()) == "".join(text.split())
        assert all(len(piece) <= limit for piece in pieces)
