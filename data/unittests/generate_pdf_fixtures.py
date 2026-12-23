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
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm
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
                            ("layout_scanned_page", scanned_page)):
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
