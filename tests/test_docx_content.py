"""Everything a reader sees in a Word file must reach the chunks.

Each document is built in memory with a construct that real contracts and
reports use and that plain text extraction tends to drop.
"""

from io import BytesIO

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from docchunker import DocChunker

W = nsdecls("w")


def chunk(doc, **options) -> list:
    buffer = BytesIO()
    doc.save(buffer)
    return DocChunker(**options).process_document_bytes(buffer.getvalue(), "docx")


def text_of(doc, **options) -> str:
    return "\n".join(c.text for c in chunk(doc, **options))


def run_xml(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def define_numbering(doc, *levels: tuple[str, str], num_id: int = 1, linked_styles: tuple[str, ...] = ()) -> None:
    """Replace the numbering of a document with one multi-level list."""
    root = doc.part.numbering_part.element
    for child in list(root):
        root.remove(child)
    xml = "".join(
        f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{number_format}"/>'
        + (f'<w:pStyle w:val="{linked_styles[i]}"/>' if i < len(linked_styles) else "")
        + f'<w:lvlText w:val="{text}"/></w:lvl>'
        for i, (number_format, text) in enumerate(levels)
    )
    root.append(parse_xml(f'<w:abstractNum {W} w:abstractNumId="0">{xml}</w:abstractNum>'))
    root.append(parse_xml(f'<w:num {W} w:numId="{num_id}"><w:abstractNumId w:val="0"/></w:num>'))


def add_item(doc, text: str, level: int, num_id: int = 1, **kwargs):
    paragraph = doc.add_paragraph(text, **kwargs)
    numbering = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    numbering.get_or_add_ilvl().val = level
    numbering.get_or_add_numId().val = num_id
    return paragraph


class TestGeneratedNumbers:
    """Word stores "7.3" as a rule, not as text. People search for "7.3"."""

    def test_clause_numbers_are_in_the_chunk(self):
        doc = Document()
        define_numbering(doc, ("decimal", "Art. %1."), ("decimal", "(%2)"), ("lowerLetter", "%3)"))
        for text, level in (("Durata", 0), ("Contractul începe la semnare.", 1),
                            ("Încetarea", 0), ("Contractul încetează:", 1),
                            ("la termen;", 2), ("prin acord.", 2)):
            add_item(doc, text, level)

        text = text_of(doc)
        for line in ("Art. 1. Durata", "(1) Contractul începe", "Art. 2. Încetarea",
                     "(1) Contractul încetează:", "a) la termen;", "b) prin acord."):
            assert line in text

    def test_numbers_of_headings_come_from_their_style(self):
        doc = Document()
        define_numbering(doc, ("decimal", "%1"), ("decimal", "%1.%2"), linked_styles=("Heading1", "Heading2"))
        for name in ("Heading 1", "Heading 2"):
            doc.styles[name].element.get_or_add_pPr().append(
                parse_xml(f'<w:numPr {W}><w:numId w:val="1"/></w:numPr>'))
        doc.add_heading("Scope", 1)
        doc.add_heading("Terms", 1)
        doc.add_heading("Notice", 2)
        doc.add_paragraph("Thirty days.")

        last = chunk(doc)[-1]
        assert last.metadata["headings"] == ["2 Terms", "2.1 Notice"]

    def test_a_section_break_alone_takes_no_number(self):
        """Common in contracts with a cover page: the break before the first clause
        has the heading style, and every clause after it came out one too high."""
        doc = Document()
        define_numbering(doc, ("decimal", "%1."))
        add_item(doc, "", 0)._p.pPr.append(parse_xml(f"<w:sectPr {W}/>"))
        add_item(doc, "The Supplier provides the Service.", 0)
        last = add_item(doc, "The Customer pays the fees.", 0)  # text and a break: this one counts
        last._p.pPr.append(parse_xml(f"<w:sectPr {W}/>"))
        add_item(doc, "The agreement ends after a year.", 0)
        text = text_of(doc)
        assert "1. The Supplier" in text
        assert "2. The Customer" in text
        assert "3. The agreement" in text

    def test_numbering_formats_and_restarts(self):
        doc = Document()
        define_numbering(doc, ("upperRoman", "%1."), ("lowerLetter", "%2)"), ("decimalZero", "%1-%3"))
        for level in (0, 1, 1, 2, 0, 1, 2):
            add_item(doc, f"item at level {level}", level)
        labels = [line.split(" item")[0].strip() for line in text_of(doc).splitlines()]
        assert labels == ["I.", "a)", "b)", "I-01", "II.", "a)", "II-01"]

    def test_a_separate_list_can_start_at_another_number(self):
        doc = Document()
        define_numbering(doc, ("decimal", "%1."))
        doc.part.numbering_part.element.append(parse_xml(
            f'<w:num {W} w:numId="2"><w:abstractNumId w:val="0"/>'
            '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="5"/></w:lvlOverride></w:num>'))
        add_item(doc, "first", 0, num_id=1)
        doc.add_paragraph("Between the lists.")
        add_item(doc, "fifth", 0, num_id=2)
        add_item(doc, "sixth", 0, num_id=2)
        text = text_of(doc)
        assert "1. first" in text and "5. fifth" in text and "6. sixth" in text

    def test_no_number_is_invented(self):
        """Bullets stay bullets. Earlier versions printed every second level as "2."."""
        doc = Document()
        define_numbering(doc, ("bullet", "•"), ("bullet", "o"))
        for text, level in (("top", 0), ("nested", 1), ("nested too", 1)):
            add_item(doc, text, level)
        assert text_of(doc).split() == "- top - nested - nested too".split()

    def test_typed_markers_are_not_doubled(self):
        doc = Document()
        doc.add_paragraph("- typed dash")
        doc.add_paragraph("1. typed number")
        assert text_of(doc).splitlines() == ["- typed dash", "1. typed number"]


class TestVisibleText:
    def test_tracked_changes_are_read_as_accepted(self):
        doc = Document()
        paragraph = doc.add_paragraph("The notice period is ")
        mark = 'w:id="1" w:author="A" w:date="2026-01-01T00:00:00Z"'
        paragraph._p.append(parse_xml(
            f'<w:del {W} {mark}><w:r><w:delText>30</w:delText></w:r></w:del>'))
        paragraph._p.append(parse_xml(f'<w:ins {W} {mark}>{run_xml("60")}</w:ins>'))
        paragraph.add_run(" days.")
        assert text_of(doc) == "The notice period is 60 days."

    def test_moved_text_appears_once(self):
        doc = Document()
        mark = 'w:id="1" w:author="A" w:date="2026-01-01T00:00:00Z"'
        doc.add_paragraph("Old place: ")._p.append(
            parse_xml(f'<w:moveFrom {W} {mark}>{run_xml("moved words")}</w:moveFrom>'))
        doc.add_paragraph("New place: ")._p.append(
            parse_xml(f'<w:moveTo {W} {mark}>{run_xml("moved words")}</w:moveTo>'))
        text = text_of(doc)
        assert text.count("moved words") == 1
        assert "New place: moved words" in text

    def test_filled_in_template_fields(self):
        """Contract templates keep names and dates in content controls."""
        doc = Document()
        paragraph = doc.add_paragraph("Supplier: ")
        paragraph._p.append(parse_xml(
            f'<w:sdt {W}><w:sdtContent>{run_xml("Alfa SRL")}</w:sdtContent></w:sdt>'))
        doc.element.body.insert(1, parse_xml(
            f'<w:sdt {W}><w:sdtContent><w:p>{run_xml("A whole paragraph in a control.")}</w:p>'
            f'</w:sdtContent></w:sdt>'))
        text = text_of(doc)
        assert "Supplier: Alfa SRL" in text
        assert "A whole paragraph in a control." in text

    def test_field_results_but_not_their_codes(self):
        doc = Document()
        doc.add_paragraph("See clause ")._p.append(parse_xml(
            f'<w:fldSimple {W} w:instr=" REF _Ref1 "><w:r><w:t>7.3</w:t></w:r></w:fldSimple>'))
        paragraph = doc.add_paragraph("Dated ")
        for xml in ('<w:fldChar w:fldCharType="begin"/>', "<w:instrText>DATE</w:instrText>",
                    '<w:fldChar w:fldCharType="separate"/>', "<w:t>24 December</w:t>",
                    '<w:fldChar w:fldCharType="end"/>'):
            paragraph._p.append(parse_xml(f"<w:r {W}>{xml}</w:r>"))
        assert text_of(doc) == "See clause 7.3\n\nDated 24 December"

    def test_text_boxes_are_read_once(self):
        """Word stores a text box twice, in a new and in a legacy format."""
        doc = Document()
        paragraph = doc.add_paragraph("Anchor paragraph.")
        box = f"<w:txbxContent><w:p>{run_xml('Text in a box.')}</w:p></w:txbxContent>"
        paragraph._p.append(parse_xml(
            f'<w:r {W} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            'xmlns:v="urn:schemas-microsoft-com:vml"><mc:AlternateContent>'
            f'<mc:Choice Requires="wps"><w:drawing>{box}</w:drawing></mc:Choice>'
            f"<mc:Fallback><w:pict><v:textbox>{box}</v:textbox></w:pict></mc:Fallback>"
            "</mc:AlternateContent></w:r>"))
        assert text_of(doc) == "Anchor paragraph.\n\nText in a box."

    def test_footnotes_follow_the_sentence_that_cites_them(self):
        doc = Document()
        notes = (f'<w:footnotes {W}><w:footnote w:type="separator" w:id="0"><w:p/></w:footnote>'
                 f'<w:footnote w:id="7"><w:p>{run_xml("Except in December.")}</w:p></w:footnote></w:footnotes>')
        part = Part(PackURI("/word/footnotes.xml"),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
                    notes.encode(), doc.part.package)
        doc.part.relate_to(part, RT.FOOTNOTES)
        paragraph = doc.add_paragraph("Payment is due in 30 days")
        paragraph._p.append(parse_xml(f'<w:r {W}><w:footnoteReference w:id="7"/></w:r>'))
        paragraph.add_run(".")
        assert text_of(doc) == "Payment is due in 30 days[1].\n\n[1] Except in December."

    def test_footnote_of_a_clause_stays_with_the_clause(self):
        doc = Document()
        define_numbering(doc, ("decimal", "%1."))
        notes = (f'<w:footnotes {W}><w:footnote w:id="7"><w:p>{run_xml("Except in December.")}</w:p>'
                 "</w:footnote></w:footnotes>")
        doc.part.relate_to(Part(PackURI("/word/footnotes.xml"), "application/xml", notes.encode(),
                                doc.part.package), RT.FOOTNOTES)
        add_item(doc, "Payment is due in 30 days", 0)._p.append(
            parse_xml(f'<w:r {W}><w:footnoteReference w:id="7"/></w:r>'))
        add_item(doc, "Interest is 5%.", 0)
        assert text_of(doc).splitlines() == [
            "1. Payment is due in 30 days[1]", "  [1] Except in December.", "2. Interest is 5%."]

    def test_tables_inside_cells(self):
        doc = Document()
        table = doc.add_table(2, 2)
        table.cell(0, 0).text, table.cell(0, 1).text = "Leave", "Details"
        table.cell(1, 0).text = "Medical"
        inner = table.cell(1, 1).add_table(2, 2)
        for cell, text in zip((c for r in inner.rows for c in r.cells), ("From", "To", "day 1", "day 90")):
            cell.text = text
        assert text_of(doc) == "Leave: Medical | Details: From / To; day 1 / day 90"

    def test_automatic_row_numbers_in_tables(self):
        doc = Document()
        define_numbering(doc, ("decimal", "%1."))
        table = doc.add_table(3, 2)
        table.cell(0, 0).text, table.cell(0, 1).text = "No.", "Product"
        for row, name in ((1, "Pump"), (2, "Valve")):
            numbering = table.cell(row, 0).paragraphs[0]._p.get_or_add_pPr().get_or_add_numPr()
            numbering.get_or_add_numId().val = 1
            table.cell(row, 1).text = name
        assert text_of(doc) == "No.: 1. | Product: Pump\nNo.: 2. | Product: Valve"

    def test_page_header_and_footer_come_once_without_page_numbers(self):
        doc = Document()
        doc.sections[0].header.paragraphs[0].text = "Contract no. 45/2027"
        doc.sections[0].footer.paragraphs[0].text = "Page 1 of 3"
        doc.add_heading("Scope", 1)
        doc.add_paragraph("Text.")
        assert [c.text for c in chunk(doc)] == ["H1: Scope\n---\nContract no. 45/2027\n\nText."]

    def test_introduction_above_the_first_heading_stands_alone(self):
        doc = Document()
        doc.add_paragraph("This policy covers the premises named in the schedule.")
        doc.add_heading("Scope", 1)
        doc.add_paragraph("Text.")
        assert len(chunk(doc)) == 2

    def test_table_of_contents_is_left_out(self):
        """It repeats every heading and would match every question."""
        doc = Document()
        toc = doc.styles.add_style("toc 1", WD_STYLE_TYPE.PARAGRAPH)
        doc.add_paragraph("Termination\t7", style=toc)
        doc.add_heading("Termination", 1)
        doc.add_paragraph("Thirty days.")
        assert text_of(doc) == "H1: Termination\n---\nThirty days."


class TestHeadingStyles:
    def test_custom_style_based_on_a_heading(self):
        doc = Document()
        style = doc.styles.add_style("Titlu capitol", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = doc.styles["Heading 1"]
        doc.add_paragraph("Concedii", style=style)
        doc.add_paragraph("Minimum 20 de zile.")
        assert chunk(doc)[0].metadata["headings"] == ["Concedii"]

    def test_outline_level_makes_a_heading(self):
        doc = Document()
        paragraph = doc.add_paragraph("Visible in the navigation pane")
        paragraph._p.get_or_add_pPr().append(parse_xml(f'<w:outlineLvl {W} w:val="1"/>'))
        doc.add_paragraph("Text below.")
        assert chunk(doc)[0].metadata["headings"] == ["", "Visible in the navigation pane"]

    def test_style_name_that_only_starts_like_a_heading(self):
        """Used to stop with "invalid literal for int()"."""
        doc = Document()
        style = doc.styles.add_style("Heading Chapter", WD_STYLE_TYPE.PARAGRAPH)
        doc.add_paragraph("Chapter I", style=style)
        doc.add_paragraph("Text.")
        assert chunk(doc)[0].metadata["headings"] == ["Chapter I"]

    def test_whole_clause_in_a_heading_style_is_text(self):
        """Legal templates number clauses with heading styles."""
        doc = Document()
        clause = "The Supplier shall deliver the goods to the place agreed in writing. " * 4
        doc.add_heading("Delivery", 1)
        doc.add_heading(clause.strip(), 2)
        chunks = chunk(doc)
        assert [c.metadata["headings"] for c in chunks] == [["Delivery"]]
        assert clause.strip() in chunks[0].text

    def test_numbered_bold_line_is_a_title_without_heading_styles(self):
        doc = Document()
        define_numbering(doc, ("decimal", "%1."), ("decimal", "%1.%2."))
        for title, body in (("Obiectul contractului", "Furnizorul livrează bunurile."),
                            ("Prețul", "Prețul se plătește în 30 de zile.")):
            add_item(doc, "", 0).add_run(title).bold = True
            add_item(doc, body, 1)
        chunks = chunk(doc)
        assert [c.metadata["headings"] for c in chunks] == [["1. Obiectul contractului"], ["2. Prețul"]]
        assert "2.1. Prețul se plătește" in chunks[1].text


class TestLists:
    def test_built_in_list_styles_nest_by_their_level(self):
        doc = Document()
        for text, style in (("Phase", "List Bullet"), ("Step", "List Bullet 2"), ("Detail", "List Bullet 3")):
            doc.add_paragraph(text, style=style)
        assert text_of(doc).splitlines() == ["- Phase", "    - Step", "        - Detail"]

    def test_bullets_nest_under_a_numbered_step(self):
        doc = Document()
        define_numbering(doc, ("decimal", "%1."))
        root = doc.part.numbering_part.element
        root.insert(1, parse_xml(
            f'<w:abstractNum {W} w:abstractNumId="1"><w:lvl w:ilvl="1"><w:numFmt w:val="bullet"/>'
            '<w:lvlText w:val="•"/></w:lvl></w:abstractNum>'))
        root.append(parse_xml(f'<w:num {W} w:numId="2"><w:abstractNumId w:val="1"/></w:num>'))
        add_item(doc, "Prepare", 0, num_id=1)
        add_item(doc, "paper", 1, num_id=2)
        add_item(doc, "Print", 0, num_id=1)
        assert text_of(doc).splitlines() == ["1. Prepare", "    - paper", "2. Print"]

    def test_indented_text_belongs_to_the_item_above(self):
        doc = Document()
        define_numbering(doc, ("decimal", "%1."))
        add_item(doc, "Shut the valve.", 0)
        doc.add_paragraph("Wait ten minutes.", style="List Continue")
        add_item(doc, "Open the lid.", 0)
        chunks = chunk(doc)
        assert len(chunks) == 1
        assert chunks[0].text.splitlines() == ["1. Shut the valve.", "  Wait ten minutes.", "2. Open the lid."]

    @pytest.mark.parametrize("text", [
        "24.12.2026 is the deadline.", "10.000 lei is the limit.", "1.5 million units were sold.",
    ])
    def test_dates_and_amounts_are_not_list_items(self, text):
        doc = Document()
        doc.add_paragraph(text)
        assert chunk(doc)[0].metadata["node_type"] == "paragraph"


class TestUnreadableFiles:
    @pytest.mark.parametrize("content", [b"not a zip file", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600])
    def test_clear_message(self, content):
        with pytest.raises(ValueError, match="cannot be read as DOCX"):
            DocChunker().process_document_bytes(content, "docx")


def test_time_grows_with_the_length_of_the_document():
    """4,000 paragraphs used to take 15 seconds because each one was searched for."""
    from time import perf_counter

    doc = Document()
    for i in range(3000):
        doc.add_paragraph(f"Paragraph {i} with some text.")
    buffer = BytesIO()
    doc.save(buffer)
    start = perf_counter()
    DocChunker().process_document_bytes(buffer.getvalue(), "docx")
    assert perf_counter() - start < 5
