"""Generate the PDF layout fixtures used by tests/test_pdf_content.py.

Run from the repository root. Needs LibreOffice (``soffice``) on the path, so
the PDFs have the quirks of a real office program:

    python data/unittests/generate_pdf_fixtures.py

The files are committed, so the tests need neither this script nor LibreOffice.
"""

import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt
from PIL import Image, ImageDraw

OUTPUT_DIR = Path(__file__).parent
W = nsdecls("w")

LEAVE = (
    "Salariatul are dreptul la un concediu de odihnă anual plătit, iar durata minimă este stabilită prin "
    "contractul colectiv aplicabil. Angajatorul programează concediile până la sfârșitul anului calendaristic "
    "pentru anul următor, cu consultarea sindicatului sau a reprezentanților salariaților. "
)


def running_header_and_footer(doc) -> None:
    section = doc.sections[0]
    section.header.paragraphs[0].text = "Regulament intern Exemplu SRL"
    paragraph = section.footer.paragraphs[0]
    paragraph.add_run("Pagina ")
    for xml in ('<w:fldChar {} w:fldCharType="begin"/>', "<w:instrText {}>PAGE</w:instrText>",
                '<w:fldChar {} w:fldCharType="end"/>'):
        paragraph.add_run()._r.append(parse_xml(xml.format(W)))


def two_columns() -> Document:
    """Numbered paragraphs under a title that runs across both columns."""
    doc = Document()
    doc.add_heading("Regulament de ordine interioară pentru toți angajații companiei", 1)
    section = doc.add_section(0)  # continuous
    columns = section._sectPr.find(qn("w:cols"))
    columns.set(qn("w:num"), "2")
    columns.set(qn("w:space"), "500")
    for i in range(1, 13):
        doc.add_paragraph(f"[{i:02d}] {LEAVE}")
    return doc


def long_table() -> Document:
    """A table over several pages whose header is not repeated."""
    doc = Document()
    running_header_and_footer(doc)
    doc.add_heading("Lista de prețuri", 1)
    doc.add_paragraph("Prețurile sunt valabile în 2027:")
    table = doc.add_table(90, 3)
    table.style = "Table Grid"
    for i, row in enumerate(table.rows):
        values = ("Cod", "Produs", "Preț") if i == 0 else (f"P{i:03d}", f"Produsul {i}", f"{i * 10} lei")
        for cell, value in zip(row.cells, values):
            cell.text = value
    doc.add_paragraph("Notă finală după tabel.")
    return doc


def running_text() -> Document:
    """Chapters with bold words in sentences, over several pages."""
    doc = Document()
    running_header_and_footer(doc)
    for chapter in range(1, 5):
        doc.add_heading(f"{chapter}. Timpul de muncă", 1)
        for i in range(1, 5):
            paragraph = doc.add_paragraph(f"({i}) ")
            paragraph.add_run("Termenul").bold = True
            paragraph.add_run(" este de ")
            paragraph.add_run("30 de zile").bold = True
            paragraph.add_run(f" lucrătoare. {LEAVE}")
        doc.add_paragraph("Pașii procedurii:")
        doc.add_paragraph("1. Cererea se depune la registratură.")
        doc.add_paragraph("2. Răspunsul se comunică în scris.")
    return doc


def merged_cells() -> Document:
    """A title row, a category over two rows and a total over three columns."""
    doc = Document()
    table = doc.add_table(6, 4)
    table.style = "Table Grid"
    rows = (("Oferta 2027", "", "", ""), ("Tip", "Produs", "Cantitate", "Preț"),
            ("Pompe", "Pompă mică", "2", "4500"), ("", "Pompă mare", "3", "800"),
            ("Diverse", "", "1", "120"), ("Total", "", "", "11520"))
    for row, values in zip(table.rows, rows):
        for cell, value in zip(row.cells, values):
            cell.text = value
    table.cell(0, 0).merge(table.cell(0, 3))
    table.cell(2, 0).merge(table.cell(3, 0))
    table.cell(5, 0).merge(table.cell(5, 2))
    return doc


def tables_without_lines() -> Document:
    """A price list, a table with long cells, and three columns of text."""
    doc = Document()
    doc.add_heading("Lista de prețuri", 1)
    prices = doc.add_table(13, 3)
    for i, row in enumerate(prices.rows):
        values = ("Cod", "Produs", "Preț") if i == 0 else (f"P{i:03d}", f"Produsul {i}", f"{i * 10} lei")
        for cell, value in zip(row.cells, values):
            cell.text = value
    doc.add_heading("Termene", 1)
    doc.add_paragraph("Termenele se calculează în zile lucrătoare de la primirea cererii complete la registratura generală.")
    terms = doc.add_table(3, 3)
    rows = (("Cerere", "Documente", "Termen"),
            ("Concediu fără plată", "Cererea semnată de salariat și avizul șefului direct, depuse la registratură", "10 zile"),
            ("Adeverință de venit", "Cererea scrisă, cu precizarea instituției căreia îi este destinată adeverința", "3 zile"))
    for row, values in zip(terms.rows, rows):
        for cell, value in zip(row.cells, values):
            cell.text = value
            cell.add_paragraph()
    section = doc.add_section(2)  # new page
    columns = section._sectPr.find(qn("w:cols"))
    columns.set(qn("w:num"), "3")
    columns.set(qn("w:space"), "400")
    for i in range(1, 10):
        doc.add_paragraph(f"[{i:02d}] {LEAVE}")
    return doc


def resume() -> Document:
    """A justified CV of an invented person: dates in front of the job titles,
    bold words at the start of list items, underlined section titles."""
    doc = Document()
    doc.styles["Normal"].font.name = "Liberation Sans"
    doc.styles["Normal"].font.size = Pt(11)
    doc.styles["Normal"].paragraph_format.space_after = Pt(0)
    section = doc.sections[0]
    section.left_margin = section.right_margin = Cm(1.3)

    def line(text, bold=False, size=11, underline=False, align=None, before=0):
        paragraph = doc.add_paragraph()
        run = paragraph.add_run(text)
        run.bold, run.underline, run.font.size = bold, underline, Pt(size)
        paragraph.alignment = align
        paragraph.paragraph_format.space_before = Pt(before)
        paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(4.2))
        return paragraph

    def item(lead, text, level=0):
        paragraph = doc.add_paragraph(style="List Bullet 2" if level else "List Bullet")
        paragraph.add_run(lead).bold = True
        paragraph.add_run(text)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    centre = WD_ALIGN_PARAGRAPH.CENTER
    line("Ana Exemplu", bold=True, size=16, align=centre)
    line("ana@example.com", bold=True, size=12, align=centre)
    line("Work Experience", bold=True, size=12, underline=True, before=12)
    jobs = (("Aug 2025-Present", "Platform Engineer, Self-employed, Remote"),
            ("Jul 2023-Aug 2025", "Software Engineer, Exemplu Bank, Cluj, Romania"),
            ("Jan 2022-Jul 2023", "Data Engineer, Sample Maps, Cluj, Romania"),
            ("Oct 2020-Dec 2021", "Data Analyst, Test Works, Leeds, UK"))
    for number, (dates, title) in enumerate(jobs, 1):
        line(f"{dates}\t{title}", bold=True, size=12, before=12)
        item("", "Maintains the systems that the other teams build on, from the first draft to daily operation")
        item("", f"Selected projects of job {number}:")
        item("Ticket pipeline (software company; owner and technical lead): ",
             "multi-stage pipeline that takes a request from ticket to release, with approvals by people, checks "
             "on every change and limits on cost; used by four teams in two countries.", 1)
        item("Measurement of internationalisation (public administration): ",
             "exposed misunderstandings in telecommunications documentation and reorganised "
             "responsibilities internationally; recommendations redirected the client's strategy.", 1)
        item("", "Tech stack: Python, PostgreSQL, Docker")
    line("Training and Qualifications", bold=True, size=12, underline=True, before=12)
    for dates, title in (("Sep 2025", "Certified Example Practitioner"), ("Jan 2024", "Sample Cloud Fundamentals"),
                         ("Mar 2021", "Project Management, Foundation Level")):
        line(f"{dates}\t{title}", bold=True, size=12)
    line("Education", bold=True, size=12, underline=True, before=12)
    line("2015-2019\tUniversity of Examples", bold=True)
    line("\tBSc Mathematics, First Class Honours", bold=True)
    return doc


def scanned_page() -> Document:
    """One page of text and one that is only a picture of text."""
    picture = Image.new("L", (900, 300), 255)
    ImageDraw.Draw(picture).text((40, 120), "This page was scanned.", fill=0, font_size=40)
    doc = Document()
    doc.add_paragraph("This page has real text.")
    doc.add_page_break()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "scan.png"
        picture.save(path)
        doc.add_picture(str(path), width=Cm(15))
    return doc


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        for name, build in (("layout_two_columns", two_columns), ("layout_long_table", long_table),
                            ("layout_running_text", running_text), ("layout_merged_cells", merged_cells),
                            ("layout_open_tables", tables_without_lines),
                            ("layout_resume", resume), ("layout_scanned_page", scanned_page)):
            source = Path(folder) / f"{name}.docx"
            build().save(source)
            subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(OUTPUT_DIR),
                            str(source)], check=True, capture_output=True)
            if name in ("layout_running_text", "layout_merged_cells"):
                (OUTPUT_DIR / f"{name}.docx").write_bytes(source.read_bytes())
        source = Path(folder) / "password.docx"
        doc = Document()
        doc.add_paragraph("Secret.")
        doc.save(source)
        options = 'pdf:writer_pdf_Export:{"EncryptFile":{"type":"boolean","value":"true"},' \
                  '"DocumentOpenPassword":{"type":"string","value":"secret"}}'
        subprocess.run(["soffice", "--headless", "--convert-to", options, "--outdir", str(OUTPUT_DIR),
                        str(source)], check=True, capture_output=True)


if __name__ == "__main__":
    main()
