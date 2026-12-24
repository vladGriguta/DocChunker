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
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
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


def numbered_lines() -> Document:
    """A contract with line numbers in the margin, then two hard tables.

    One table breaks its numbers over two lines, the other has no lines, runs
    over several pages and names its columns only once.
    """
    doc = Document()
    sentence = ("The Supplier delivers the equipment to the address in Annex 1, and the Customer checks it "
                "within ten days of delivery. ")
    for number in range(1, 7):
        doc.add_paragraph(f"Article {number}").paragraph_format.space_after = Pt(0)
        paragraph = doc.add_paragraph(sentence * 3)
        paragraph.paragraph_format.space_after = Pt(0)
    paragraph = doc.add_paragraph("The amount is ")
    for text in ("in euro", " and "):
        paragraph.add_run(text).font.highlight_color = WD_COLOR_INDEX.YELLOW if text == "in euro" else None
    paragraph.add_run("without tax").font.highlight_color = WD_COLOR_INDEX.BRIGHT_GREEN
    paragraph.add_run(" for each delivery.")
    for text in ("IV.A.1. The first clause ends here.", "IV.A.2. The second clause ends here."):
        doc.add_paragraph(text).paragraph_format.space_after = Pt(0)
    doc.sections[0]._sectPr.append(parse_xml(f'<w:lnNumType {W} w:countBy="1" w:restart="newPage"/>'))

    section = doc.add_section(WD_SECTION.NEW_PAGE)
    for mark in section._sectPr.findall(qn("w:lnNumType")):
        section._sectPr.remove(mark)
    doc.add_paragraph("Sales by quarter:")
    table = doc.add_table(3, 3)
    table.style = "Table Grid"
    table.autofit = False
    rows = (("Team", "First", "Second"), ("North", "$278,000", "$312,000"), ("South", "$145,000", "$190,000"))
    for row, values in zip(table.rows, rows):
        for cell, value, width in zip(row.cells, values, (4, 1.9, 1.9)):
            cell.width = Cm(width)
            cell.text = value

    doc.add_heading("Revisions", 1)
    table = doc.add_table(1, 4)
    for cell, name in zip(table.rows[0].cells, ("Revision", "Author", "Change", "Pages")):
        cell.text = name
    changes = ("Initial issue", "Corrected the torque values in section four and added a note on the wrench",
               "New supplier for the seals", "Added inspection intervals after the audit of the northern plant")
    for number in range(40):
        values = (f"R{number:02d}", ("Mara", "Tomas", "Ines")[number % 3], changes[number % 4], str(200 + number))
        for cell, value in zip(table.add_row().cells, values):
            cell.text = value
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


def bank_statement() -> bytes:
    """Three accounts of an invented company, one on each page.

    Laid out like a web page printed to PDF: each table line is drawn cell by
    cell, only the column names have a background, account details stand beside
    an address, and a footer in small print has two columns. Drawn by hand,
    because an office program does not make such files.
    """
    def show(x, y, text, size=7.5, font="F1", right=False):
        if right:  # digits of Helvetica are 0.556 wide, spaces and dots 0.278
            x -= size * sum(0.278 if c in " .," else 0.333 if c == "-" else 0.556 for c in text)
        text = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        return f"BT /{font} {size} Tf {x:.2f} {842 - y:.2f} Td ({text}) Tj ET"

    def cells(edges, y, height):
        return [f"{a} {842 - y - height:.2f} {b - a} {height} re f" for a, b in zip(edges, edges[1:])]

    def page(number, currency, rows, balance):
        out = [show(356, 62, "Account statement", 20, "F2"), show(46, 116, "NORTHWIND TRADING LTD", 12, "F2")]
        for y, text in zip((129, 139.5, 150, 160.5), ("Flat 7, Mill House", "12 Harbour Street", "BS1 4XX", "Bristol")):
            out.append(show(46, y, text))
        details = (("Account name", "Main"), ("Currency", currency), ("Type", "Local"), ("Account number", "00012345"),
                   ("Sort code", "00-00-00"), ("Reference", f"NW-{number}"))
        for i, (label, value) in enumerate(details):
            out += [show(334, 139.5 + 12 * i, label), show(431, 139.5 + 12 * i, value)]
        out.append(show(46, 290, "Balance summary", 11.5, "F2"))
        for i, (label, value) in enumerate(zip(("Opening balance", "Money in", "Money out", "Closing balance"), balance)):
            out += [show(47, 320 + 22.5 * i, label), show(248, 320 + 22.5 * i, value, right=True)]
            if i < 3:
                out += cells((46, 164, 249), 327 + 22.5 * i, 0.8)
        out.append(show(46, 408, "Your money is protected up to the legal limit.", 6))
        out.append(show(46, 463, "Transactions from 1 to 31 March 2025", 12, "F2"))
        edges = (46, 122, 173, 326, 402, 479, 555)
        out += ["0.93 g", *cells(edges, 471, 21), "0 g"]
        for x, name, right in ((48, "Date", 0), (175, "Description", 0), (401, "Money out", 1), (477, "Money in", 1),
                               (554, "Balance", 1)):
            out.append(show(x - (34 if right else 0), 487, name, 8, "F2"))
        y = 492
        for date, kind, text, note, paid, received, left in rows:
            out += [show(48, y + 15, date), show(124, y + 15, kind), show(175, y + 15, text),
                    show(175, y + 26, note, 6), show(401, y + 15, paid, right=True),
                    show(477, y + 15, received, right=True), show(554, y + 15, left, right=True)]
            y += 31
            out += cells(edges, y, 0.8)
        for y, text, size in ((772, "Report a lost or stolen card", 6), (779.5, "+44 20 7946 0000", 4.5),
                              (786.5, "Get help directly in the app", 6), (793.5, "Scan the code", 4.5)):
            out.append(show(72, y, text, size))
        legal = ("Example Bank plc is authorised by an invented regulator and registered in an invented country. Its "
                 "registered office is at", "1 Sample Square, Exampletown, and its office hours are printed on the back "
                 "of every card that the bank sends to customers.", "Deposits are protected by a scheme with some "
                 "exceptions, which the bank explains in a separate leaflet that is free in", "every branch. If a "
                 "payment is missing from this statement, write to the bank within thirteen months of the day on",
                 "which it was made. The bank will answer within fifteen working days.")
        out += [show(156, 772 + 5.8 * i, text, 4.5) for i, text in enumerate(legal)]
        return "\n".join(out)

    pages = [
        page(1, "EUR", [
            ("27 Mar 2025", "TRF", "To Anna Example", "ID: 1111-aaaa", "1 450.00", "", "3 810.25"),
            ("19 Mar 2025", "CAR", "Paper and toner", "ID: 2222-bbbb", "86.40", "", "5 260.25"),
            ("5 Mar 2025", "TOP", "From Contoso Ltd", "ID: 3333-cccc", "", "4 800.00", "5 346.65"),
        ], ("546.65", "4 800.00", "- 1 536.40", "3 810.25")),
        page(2, "GBP", [
            ("21 Mar 2025", "TOP", "From Fabrikam Ltd", "ID: 4444-dddd", "", "2 730.00", "6 280.00"),
            ("4 Mar 2025", "TRF", "To Anna Example", "ID: 5555-eeee", "600.00", "", "3 550.00"),
        ], ("4 150.00", "2 730.00", "- 600.00", "6 280.00")),
        page(3, "USD", [
            ("12 Mar 2025", "CAR", "Web hosting", "ID: 6666-ffff", "14.30", "", "52.10"),
            ("3 Mar 2025", "CAR", "Domain name", "ID: 7777-abcd", "9.20", "", "66.40"),
        ], ("75.60", "0.00", "- 23.50", "52.10")),
    ]
    return write_pdf(pages)


def show(x, y, text, size=9, up=False) -> str:
    text = text.replace("(", r"\(").replace(")", r"\)")
    turn = "0 1 -1 0" if up else "1 0 0 1"
    return f"BT /F1 {size} Tf {turn} {x} {842 - y} Tm ({text}) Tj ET"


def odd_layouts() -> bytes:
    """Invented members on cards, a table whose last row goes on on the next page,
    cells with a coloured background and a table with lines around its names only."""
    page = [show(60, 60, "Members of the club")]
    people = (("Ann Lee", "Parent's", "Bo Lee", "Hull"), ("Cy Day", "Partner's", "Di Day", "Leeds"),
              ("Ed Fox", "Parent's", "Flo Fox", "York"), ("Gus Hay", "Partner's", "Ida Hay", "Hull"),
              ("Jo Kay", "Parent's", "Kit Kay", "Leeds"), ("Liz May", "Partner's", "Max May", "York"))
    for i, (name, kind, other, town) in enumerate(people):
        x, y = 60 + 160 * (i % 3), 80 + 90 * (i // 3)
        page += [f"{x} {842 - y - 80} 150 80 re S", show(x + 5, y + 14, str(i + 1)), show(x + 100, y + 14, f"M-{i + 101}"),
                 show(x + 5, y + 30, f"Name : {name}"), show(x + 5, y + 46, kind), show(x + 5, y + 54, f"Name : {other}"),
                 show(x + 5, y + 72, f"Town : {town}")]
    rows = [("Order", "Goods", "Remarks")]
    rows += [(f"A-{i}", f"Paper of kind {i}", f"Leave with shop {i}") for i in range(1, 6)]
    columns = (60, 200, 380)
    page += [show(60, 600, "Orders of the week")]
    page += [show(x, 640 + 30 * i, cell) for i, row in enumerate(rows) for x, cell in zip(columns, row)]
    rest = [show(200, 60, "A4 and A3 sheets"), show(380, 60, "North gate only")]
    rest += [show(x, 90 + 30 * i, cell) for i in range(3)
             for x, cell in zip(columns, (f"B-{i}", f"Ink of kind {i}", f"Call shop {i}"))]
    return write_pdf(["\n".join(page), "\n".join(rest), shaded_cells(), expenses(), accounts(),
                      *repeated_names(), three_columns(), shared_names()])


def shaded_cells() -> str:
    """A table as Word writes it: the colour of a cell, then one box for each line of its text."""
    page = [show(60, 60, "Stock of the shop")]
    rows = [(20, (("Article",), ("In stock",), ("Shelf",))), (32, (("Lamp with", "a clip"), ("14",), ("B-2",))),
            (32, (("Desk of", "light oak"), ("3",), ("C-9",)))]
    top = 80
    for height, cells in rows:
        for x, lines in zip((60, 220, 380), cells):
            page += ["0.8 0.9 1 rg", f"{x} {842 - top - height} 160 {height} re f"]
            for i in range(len(lines)):
                page.append(f"{x + 5} {842 - top - 14 - 12 * i} 150 12 re f")
            page += ["0 g", f"{x} {842 - top - height} 160 {height} re S"]
            page += [show(x + 6, top + 11 + 12 * i, line) for i, line in enumerate(lines)]
        top += height
    return "\n".join(page)


def expenses() -> str:
    """Lines around the names of the columns only, and descriptions of more than one line."""
    edges = (60, 130, 200, 320, 480, 540)
    page = [f"{a} {842 - 100} {b - a} 20 re S" for a, b in zip(edges, edges[1:])]
    page.append(f"60 {842 - 260} 480 160 re S")
    page += [show(x + 4, 94, name, 8) for x, name in zip(edges, ("Number", "Posted", "Payee", "Description", "Amount"))]
    trips = ("Hull to York", "York to Leeds and Hull, with a stop in Selby for a visit", "Hull to Leeds",
             "Leeds to York", "Selby to Hull")
    for i, trip in enumerate(trips):
        y = 114 + 28 * i
        row = (f"T-{i + 1}", f"0{i + 1}/03/2026", "North Rail", "Travel of staff", f"{20 + i}.50")
        page += [show(x + (4 if x != 480 else 30), y, cell, 8) for x, cell in zip(edges, row)]
        page.append(show(324, y + 10, trip, 8))
    return "\n".join(page)


def accounts() -> str:
    """Invented accounts with lines above the totals only, and the names below a chart."""
    page = [show(60, 60, "Accounts of the club")]
    def row(y, side, name, now, before):
        cells = [show(60, y, side)] if side else []
        cells += [show(180, y, name)] if name else []
        return cells + [show(x - 4.5 * len(v), y, v) for x, v in ((420, now), (500, before)) if v]
    rows = [(90, "Fixed assets", "", "", ""), (102, "", "Piano", "1,140.00", "1,240.00"),
            (114, "", "Chairs", "310.50", "350.00"), (126, "", "Total fixed assets", "1,450.50", "1,590.00"),
            (150, "Current assets", "", "", ""), (162, "", "Bank account", "2,513.46", "1,910.90"),
            (174, "", "Cash in hand", "42.41", "38.10"), (186, "", "Total current assets", "2,555.87", "1,949.00")]
    for y, *cells in rows:
        page += row(y, *cells)
    page += [f"370 {842 - y} 135 0.5 re f" for y in (117, 177)]
    page.append(show(60, 260, "Visitors by month"))
    page += [f"{100 + 80 * i} {842 - 380} 30 {40 + 10 * i} re f" for i in range(5)]
    page += [show(100 + 80 * i, 395, name) for i, name in enumerate(("January", "February", "March", "April", "May"))]
    page.append(show(250, 408, "Month"))
    page.append(show(60, 640, "Payments by type"))
    for i, (name, amount) in enumerate((("Card", "- 48.50"), ("Cash", "- 12.00"), ("Refund", "3.20"), ("Fee", "0.00"))):
        page += [show(60 + 120 * i, 680, f"{name} payments"), show(60 + 120 * i, 691, amount)]
    return "\n".join(page)


def three_columns() -> str:
    """A gazette: three columns whose lines stand at different heights, and a
    running title further to the right than the text."""
    page = [show(500, 30, "Gazette of the harbour 7")]
    names = (("north", "boats"), ("middle", "cranes"), ("south", "ropes"))
    for i, (side, goods) in enumerate(names):
        text = " ".join(f"The {side} pier takes {goods} on day {day} and the keeper of it writes down"
                        f" how many {goods} came and who had sent them." for day in range(1, 6)).split()
        lines = [""]
        for word in text:
            if len(lines[-1]) + len(word) > 29:
                lines.append("")
            lines[-1] = f"{lines[-1]} {word}".strip()
        page += [show(50 + 165 * i, 80 + 4 * i + 13 * n, line) for n, line in enumerate(lines)]
    return "\n".join(page)


def shared_names() -> str:
    """A table without lines whose upper names stand above two columns each."""
    page = [show(60, 60, "Berths by season"), show(168, 90, "All of the berths"), show(308, 90, "New berths only")]
    page += [show(x, 102, name) for x, name in zip((60, 160, 215, 300, 355), ("Pier", *("Number", "Percent") * 2))]
    rows = (("North", "135", "53", "61", "48"), ("Middle", "72", "28", "39", "31"), ("South", "48", "19", "27", "21"),
            ("Island", "1,205", "47", "310", "25"))
    for i, (name, *values) in enumerate(rows):
        page.append(show(60, 120 + 14 * i, name))
        page += [show(x - 4.5 * len(v), 120 + 14 * i, v) for x, v in zip((186, 240, 326, 380), values)]
    return "\n".join(page)


def repeated_names() -> list[str]:
    """The names of the columns stand on both pages, and the break cuts a row."""
    columns = (60, 160, 340, 500)
    names = ("Revision", "Change", "Reason", "Page")
    def grid(rows, top, heights):
        edges = [*columns, 540]
        page = []
        for cells, height in zip(rows, heights):
            page += [f"{a - 4} {842 - top - height} {b - a} {height} re S" for a, b in zip(edges, edges[1:])]
            page += [show(x, top + 11 + 12 * i, line) for x, cell in zip(columns, cells)
                     for i, line in enumerate(cell.split("\n"))]
            top += height
        return "\n".join(page)
    rows = [names, *((f"R{i}", f"New valve {i}", f"Pressure too low in test {i}", str(i + 10)) for i in range(1, 5)),
            ("R5", "New pump and", "The old one was", "15")]
    rest = [names, ("", "Two hoses", "Noisy in winter", ""), ("R6", "New lamp", "Too dark", "16")]
    return [grid(rows, 640, [18] * 5 + [18]), grid(rest, 60, [18] * 3)]


def few_lines() -> bytes:
    """Tables of invented figures that lack some of their lines, one on each page."""
    def line(x0, y0, x1, y1):
        return f"{x0} {842 - y0} m {x1} {842 - y1} l S"

    def grid(xs, ys):
        return [line(x, ys[0], x, ys[-1]) for x in xs] + [line(xs[0], y, xs[-1], y) for y in ys]

    # Names written up the page, and one tall cell for each column.
    names = ("District", "Population (thousands)", "Rice (tonnes)", "Surplus (tonnes)")
    xs = (60, 180, 260, 340, 420)
    tall = [show(60, 60, "Harvest by district"), *grid(xs, (80, 200, 300))]
    tall += [show(x + (10 if i == 0 else 40), 190, name, up=i > 0) for i, (x, name) in enumerate(zip(xs, names))]
    for i, row in enumerate((("Northvale", "23", "278", "17"), ("Eastmoor", "15", "350", "130"),
                             ("Southport", "17", "623", "-10"), ("Westbrook", "6", "448", "463"))):
        tall += [show(x + 10, 220 + 20 * i, cell) for x, cell in zip(xs, row)]

    # The same for the lines between columns: only the names have them.
    xs = (60, 160, 220, 280, 340, 400)
    open_rows = [show(60, 60, "Samples by country"), *grid((60, 160, 280, 400), (80, 100)),
                 *grid(xs, (100, 120)), line(60, 80, 60, 200), line(400, 80, 400, 200)]
    open_rows += [show(65, 94, "Country"), show(200, 94, "2023"), show(320, 94, "2024")]
    open_rows += [show(x + 5, 114, name) for x, name in zip(xs[1:], ("Tests", "Positive", "Tests", "Positive"))]
    for i, row in enumerate((("Austria", "109", "0.9", "93", "1.1"), ("Germany", "123", "0.8", "290", "0.7"),
                             ("Spain", "36", "0", "40", "0"), ("Total", "268", "0.8", "423", "0.7"))):
        open_rows += [show(x + 5, 134 + 20 * i, cell) for x, cell in zip(xs, row)]
        open_rows.append(line(60, 140 + 20 * i, 400, 140 + 20 * i))

    # No line on the left and on the right.
    sides = [show(60, 60, "Growth in percent"), *[line(x, 80, x, 180) for x in (140, 220, 300)]]
    sides += [line(60, y, 380, y) for y in range(80, 181, 20)]
    for i, row in enumerate((("Year", "Finland", "Sweden", "Norway"), ("1996", "3.7", "1.6", "5.1"),
                             ("2000", "5.0", "4.5", "3.2"), ("2005", "2.9", "3.3", "2.7"), ("2010", "3.4", "6.6", "0.6"))):
        sides += [show(65 + 80 * j, 94 + 20 * i, cell) for j, cell in enumerate(row)]

    # Names of the rows beside the grid, and the totals set apart.
    beside = [show(60, 60, "Votes by town"), *grid((140, 220, 300, 380), range(80, 181, 20)),
              *grid((140, 220, 300, 380), (190, 210))]
    for i, row in enumerate((("", "Voters", "Yes", "No"), ("Alcott", "963", "439", "55"), ("Brierley", "923", "393", "40"),
                             ("Carrow", "1026", "349", "30"), ("Denby", "1212", "423", "56"))):
        beside += [show(60 + 82 * j, 94 + 20 * i, cell) for j, cell in enumerate(row)]
    beside += [show(60 + 82 * j, 204, cell) for j, cell in enumerate(("Totals", "4124", "1604", "181"))]

    # A page turned on its side.
    sideways = [show(60, 780, "Coverage by state", up=True)]
    for i, row in enumerate((("State", "Men", "Women"), ("Kerala", "2161", "3195"), ("Tamil Nadu", "2134", "2858"),
                             ("Karnataka", "2467", "2894"))):
        sideways += [show(100 + 20 * i, 775 - 150 * j, cell, up=True) for j, cell in enumerate(row)]
    sideways += [line(86 + 20 * i, 780, 86 + 20 * i, 330) for i in range(5)]
    sideways += [line(86, y, 166, y) for y in (780, 630, 480, 330)]

    # White space only: a name that covers several rows is written once.
    spaces = [show(60, 60, "Sales by region")]
    for i, row in enumerate((("Department", "Region", "First half", "Second half"), ("Electronics", "All", "523", "701"),
                             ("Furniture", "All", "393", "413"), ("Clothing", "North", "134", "343"),
                             ("", "South", "98", "255"), ("", "East", "76", "193"), ("Appliances", "All", "424", "539"))):
        spaces += [show(60 + 110 * j, 100 + 40 * i, cell) for j, cell in enumerate(row)]
    return write_pdf(["\n".join(page) for page in (tall, open_rows, sides, beside, sideways, spaces)])


def write_pdf(pages: list[str]) -> bytes:
    """A PDF from the drawing instructions of its pages."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]
    for content in pages:
        objects.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objects)} 0 R "
                       "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>")
    objects[1] = f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(f'{6 + 2 * i} 0 R' for i in range(len(pages)))}] >>"
    pdf, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n{body}\nendobj\n"
    start = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    pdf += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    return pdf.encode("latin-1")


def main() -> None:
    (OUTPUT_DIR / "layout_statement.pdf").write_bytes(bank_statement())
    (OUTPUT_DIR / "layout_few_lines.pdf").write_bytes(few_lines())
    (OUTPUT_DIR / "layout_odd.pdf").write_bytes(odd_layouts())
    with tempfile.TemporaryDirectory() as folder:
        for name, build in (("layout_two_columns", two_columns), ("layout_long_table", long_table),
                            ("layout_numbered_lines", numbered_lines),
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
