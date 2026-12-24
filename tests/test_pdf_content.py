"""Structure and reading order of real PDF files.

The fixtures come from LibreOffice (see data/unittests/generate_pdf_fixtures.py),
including its habit of drawing "ț" with another font after the rest of the line.
"""

import re
import shutil
import warnings
from pathlib import Path

import pytest

from docchunker import DocChunker
from docchunker.processors.pdf_layout import join_lines
from docchunker.processors.pdf_parser import PdfParser

DATA = Path(__file__).parent.parent / "data" / "unittests"


def chunks_of(name: str, **options) -> list:
    return DocChunker(**options).process_document(DATA / name)


def body(chunk) -> str:
    return chunk.text.split("\n---\n")[-1]


class TestReadingOrder:
    def test_columns_are_read_one_after_the_other(self):
        chunks = chunks_of("layout_two_columns.pdf")
        text = " ".join(body(c) for c in chunks)
        assert re.findall(r"\[(\d\d)\]", text) == [f"{i:02d}" for i in range(1, 13)]

    def test_title_across_the_columns_is_their_heading(self):
        chunks = chunks_of("layout_two_columns.pdf")
        title = "Regulament de ordine interioară pentru toți angajații companiei"
        assert {tuple(c.metadata["headings"]) for c in chunks} == {(title,)}

    def test_letters_from_another_font_stay_in_their_word(self):
        text = " ".join(body(c) for c in chunks_of("layout_two_columns.pdf"))
        assert text.count("până la sfârșitul anului") == 12
        assert text.count("reprezentanților salariaților.") == 12

    def test_paragraph_cut_by_a_page_break_is_whole_again(self):
        for chunk in chunks_of("layout_running_text.pdf"):
            assert re.search(r"(\.|SRL)$", chunk.text), chunk.text[-60:]


class TestTablesOverPages:
    def test_every_row_keeps_the_real_column_names(self):
        """Rows after the first page used to be labelled with another row."""
        lines = [line for c in chunks_of("layout_long_table.pdf") for line in c.text.splitlines() if "Produsul" in line]
        assert lines == [f"Cod: P{i:03d} | Produs: Produsul {i} | Preț: {i * 10} lei" for i in range(1, 90)]

    def test_page_header_and_footer_do_not_interrupt_it(self):
        chunks = chunks_of("layout_long_table.pdf")
        text = "\n".join(c.text for c in chunks)
        assert text.count("Regulament intern Exemplu SRL") == 1
        assert not re.search(r"Pagina \d", text)
        assert chunks[-1].text.endswith("Notă finală după tabel.")

    def test_introduction_is_repeated_with_the_rows(self):
        rows = [c for c in chunks_of("layout_long_table.pdf") if c.metadata["node_type"] == "table_rows"]
        assert len(rows) > 2
        assert all("Prețurile sunt valabile în 2027:" in c.text for c in rows)


class TestTablesWithoutLines:
    @pytest.fixture
    def chunks(self):
        return chunks_of("layout_open_tables.pdf", chunk_size=2000, min_chunk_size=1)

    def test_price_list(self, chunks):
        (prices,) = (c for c in chunks if c.metadata["headings"] == ["Lista de prețuri"])
        assert body(prices).splitlines() == [
            f"Cod: P{i:03d} | Produs: Produsul {i} | Preț: {i * 10} lei" for i in range(1, 13)]

    def test_cells_over_several_lines(self, chunks):
        (terms,) = (c for c in chunks if c.metadata["node_type"] == "table_rows" and "Adeverință" in c.text)
        assert body(terms).splitlines() == [
            "Cerere: Concediu fără plată | Documente: Cererea semnată de salariat și avizul șefului direct, "
            "depuse la registratură | Termen: 10 zile",
            "Cerere: Adeverință de venit | Documente: Cererea scrisă, cu precizarea instituției căreia îi este "
            "destinată adeverința | Termen: 3 zile",
        ]

    def test_three_columns_of_text_are_not_a_table(self, chunks):
        text = " ".join(body(c) for c in chunks if c.metadata["node_type"] != "table_rows")
        assert re.findall(r"\[(\d\d)\]", text) == [f"{i:02d}" for i in range(1, 10)]
        assert text.count("până la sfârșitul anului calendaristic pentru anul următor") == 9


class TestStructure:
    def test_bold_words_do_not_make_a_heading(self):
        headings = {h for c in chunks_of("layout_running_text.pdf") for h in c.metadata["headings"]}
        assert headings == {f"{i}. Timpul de muncă" for i in range(1, 5)}

    def test_list_numbers_are_kept(self):
        lists = [c for c in chunks_of("layout_running_text.pdf") if c.metadata["node_type"] == "list_container"]
        assert len(lists) == 4
        for chunk in lists:
            assert body(chunk).splitlines() == [
                "Pașii procedurii:",
                "1. Cererea se depune la registratură.",
                "2. Răspunsul se comunică în scris.",
            ]

    def test_word_and_pdf_of_one_document_give_the_same_chunks(self):
        word = [c.text for c in chunks_of("layout_running_text.docx")]
        pdf = [c.text for c in chunks_of("layout_running_text.pdf")]
        assert pdf == word

    def test_nested_lists_fixture_is_the_same_in_word_and_pdf(self):
        def lists(name: str) -> list[str]:
            return [body(c) for c in chunks_of(name) if c.metadata["node_type"] == "list_container"]

        assert lists("nested_lists.pdf") == lists("nested_lists.docx")


class TestPages:
    def test_chunks_say_on_which_page_they_start(self):
        """Without it an assistant cannot show where an answer comes from."""
        rows = [c for c in chunks_of("layout_long_table.pdf", chunk_size=600)
                if c.metadata["node_type"] == "table_rows"]
        pages = [c.metadata["page"] for c in rows]
        assert pages[0] == 1 and pages == sorted(pages) and len(set(pages)) > 1
        second_page = next(c for c in rows if c.metadata["page"] == 2)
        assert "Cod: P0" in second_page.text

    def test_word_files_have_no_pages(self):
        assert all("page" not in c.metadata for c in chunks_of("layout_running_text.docx"))


class TestFilesWithoutText:
    def test_scanned_pages_are_reported(self):
        """Silence would mean a document that is missing from the search."""
        with pytest.warns(UserWarning, match=r"No text on page\(s\) 2 of 2.*OCR"):
            chunks = chunks_of("layout_scanned_page.pdf")
        assert [c.text for c in chunks] == ["This page has real text."]

    def test_no_warning_for_normal_files(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            chunks_of("nested_lists.pdf")

    def test_password_protected(self):
        with pytest.raises(ValueError, match="password protected"):
            chunks_of("password.pdf")

    def test_damaged(self):
        with pytest.raises(ValueError, match="cannot be read as PDF"):
            DocChunker().process_document_bytes(b"%PDF-1.7 nothing else", "pdf")


class TestWordBreaks:
    VOCABULARY = frozenset({"angajatorul", "contra-valoarea", "long-term"})

    @pytest.mark.parametrize("first, second, joined", [
        ("durata stabilită de anga-", "jatorul său", "durata stabilită de angajatorul său"),
        ("plătește contra-", "valoarea lor", "plătește contra-valoarea lor"),
        ("a long-", "term contract", "a long-term contract"),
        ("ceea ce s-", "a hotărât", "ceea ce s-a hotărât"),
        ("într-", "adevăr", "într-adevăr"),
        ("lucrându-", "se zilnic", "lucrându-se zilnic"),
        ("reprezen\u00ad", "tantul", "reprezentantul"),
        ("anii 2020-", "2027", "anii 2020-2027"),
        ("sediul din Cluj-", "Napoca", "sediul din Cluj-Napoca"),
        ("cursuri pre-", "și postuniversitare", "cursuri pre- și postuniversitare"),
        ("București -", "capitala", "București - capitala"),
        ("ends here.", "Next", "ends here. Next"),
    ])
    def test_join(self, first, second, joined):
        assert join_lines(first, second, self.VOCABULARY) == joined


class TestLineMarkerDetection:
    @pytest.mark.parametrize("text, content", [
        ("●​ Phase 1: Requirements Analysis", "Phase 1: Requirements Analysis"),
        ("10.​Test case 7: User interface testing", "Test case 7: User interface testing"),
        ("- plain dash bullet", "plain dash bullet"),
        ("• round bullet", "round bullet"),
        ("3) parenthesized number", "parenthesized number"),
    ])
    def test_markers_detected_with_zero_width_separators(self, text, content):
        assert PdfParser()._detect_line_marker(text) == content

    @pytest.mark.parametrize("text", [
        "Just a paragraph.",
        "1.5 million units were sold",  # decimal number, no marker separator
        "Main project phases:",
        "",
    ])
    def test_non_list_text_returns_none(self, text):
        assert PdfParser()._detect_line_marker(text) is None


class TestIndentTiers:
    def test_x_positions_cluster_into_levels(self):
        parser = PdfParser()
        blocks = [
            {"text": "• top level", "x": 90.0},
            {"text": "• nested", "x": 108.0},
            {"text": "• deeply nested", "x": 126.0},
            {"text": "• top again", "x": 90.4},  # jitter within tolerance
            {"text": "Ordinary paragraph, ignored for tiers.", "x": 72.0},
        ]
        tiers = parser._compute_indent_tiers(blocks)
        assert len(tiers) == 3
        assert parser._indent_level(90.2, tiers) == 0
        assert parser._indent_level(108.0, tiers) == 1
        assert parser._indent_level(126.0, tiers) == 2

    def test_no_tiers_maps_to_level_zero(self):
        assert PdfParser()._indent_level(200.0, []) == 0


class TestMergedCells:
    @pytest.mark.parametrize("name", ["layout_merged_cells.pdf", "layout_merged_cells.docx"])
    def test_a_merged_cell_never_borrows_from_another(self, name):
        """The total used to come with the quantity and price of the row above."""
        chunks = chunks_of(name)
        assert [c.text.splitlines() for c in chunks] == [[
            "Oferta 2027",
            "Tip: Pompe | Produs: Pompă mică | Cantitate: 2 | Preț: 4500",
            "Tip: Pompe | Produs: Pompă mare | Cantitate: 3 | Preț: 800",
            "Tip: Diverse | Produs:  | Cantitate: 1 | Preț: 120",
            "Total | Preț: 11520",
        ]]


class TestPaths:
    def test_empty_file(self, tmp_path):
        path = tmp_path / "empty.docx"
        path.touch()
        with pytest.raises(ValueError, match="empty"):
            DocChunker().process_document(path)

    @pytest.mark.parametrize("pattern", ["*.pdf", r".*\.pdf$", r"nested_lists\.(pdf|docx)"])
    def test_folder_takes_file_patterns_and_regular_expressions(self, tmp_path, pattern):
        shutil.copy(DATA / "nested_lists.pdf", tmp_path / "nested_lists.pdf")
        assert DocChunker().process_documents(tmp_path, pattern)

    def test_folder_with_an_unreadable_file(self, tmp_path):
        for name in ("password.pdf", "nested_lists.pdf"):
            shutil.copy(DATA / name, tmp_path / name)
        (tmp_path / "~$draft.docx").write_bytes(b"lock file")
        (tmp_path / "notes.txt").write_text("other format")
        with pytest.warns(UserWarning, match=r"Skipped .*password\.pdf: This PDF is password protected") as caught:
            chunks = DocChunker().process_documents(tmp_path)
        assert len(caught) == 1
        assert {Path(c.metadata["document_id"]).name for c in chunks} == {"nested_lists.pdf"}

    def test_path_objects_and_upper_case_extensions(self, tmp_path):
        """Path objects used to fail for PDF and lose the file name for Word."""
        for name in ("nested_lists.pdf", "nested_lists.docx"):
            target = tmp_path / name.upper()
            shutil.copy(DATA / name, target)
            chunks = DocChunker().process_document(target)
            assert chunks[0].metadata["document_id"] == str(target)
