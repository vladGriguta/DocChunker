"""Tables found by their column names, and lists of labels with their values.

The pages are laid out with PDFium, so nothing but the text and its place counts.
"""

import ctypes

import pypdfium2 as pdfium
import pypdfium2.raw as raw
import pytest

from docchunker import DocChunker

WIDTH, HEIGHT = 595, 842


def make_pdf(path, pages):
    """``pages`` hold (x, y from the top, text[, size[, bold]]); a negative x is a right edge."""
    pdf = pdfium.PdfDocument.new()
    for texts in pages:
        page = pdf.new_page(WIDTH, HEIGHT)
        for x, y, text, *style in texts:
            size, bold = [*style, *(9, False)[len(style):]]
            text_object = raw.FPDFPageObj_NewTextObj(pdf, b"Helvetica-Bold" if bold else b"Helvetica", size)
            encoded = (text + "\0").encode("utf-16-le")
            raw.FPDFText_SetText(text_object, ctypes.cast(encoded, ctypes.POINTER(ctypes.c_ushort)))
            if x < 0:
                box = [ctypes.c_float() for _ in range(4)]
                raw.FPDFPageObj_GetBounds(text_object, *box)
                x = -x - box[2].value
            raw.FPDFPageObj_Transform(text_object, 1, 0, 0, 1, x, HEIGHT - y)
            raw.FPDFPage_InsertObject(page, text_object)
        page.gen_content()
    pdf.save(path)


@pytest.fixture
def text_of(tmp_path):
    def convert(*pages):
        path = tmp_path / "made.pdf"
        make_pdf(path, pages)
        return "\n".join(chunk.text for chunk in DocChunker(chunk_size=1000).process_document(str(path)))
    return convert


NAMES = [(50, 0, "Pos", 9, True), (90, 0, "Description", 9, True), (-330, 0, "Quantity", 9, True),
         (-420, -10, "Price", 9, True), (-420, 0, "each", 9, True), (-520, 0, "Amount", 9, True)]


def item(y, number, quantity, price, amount):
    return [(50, y, str(number)), (90, y, f"Garden chair {number},"), (-330, y, quantity), (-420, y, price),
            (-520, y, amount), (90, y + 11, f"oak, model G{number}")]


def names_at(y):
    return [(x, y + dy, *rest) for x, dy, *rest in NAMES]


def record(number, quantity, price, amount):
    return (f"Pos: {number} | Description: Garden chair {number}, oak, model G{number} | Quantity: {quantity}"
            f" | Price each: {price} | Amount: {amount}")


def test_descriptions_over_two_lines(text_of):
    text = text_of([*names_at(200), *item(220, 1, "4 pcs", "20.00", "80.00"), *item(250, 2, "12 pcs", "15.50", "186.00"),
                    (-420, 285, "Total"), (-520, 285, "266.00")])
    assert record(1, "4 pcs", "20.00", "80.00") in text
    assert record(2, "12 pcs", "15.50", "186.00") + "\n" in text  # the total is not a part of it


def test_items_go_on_on_the_next_page_without_the_names(text_of):
    first = [*names_at(700), *item(720, 1, "4 pcs", "20.00", "80.00"), (50, 748, "2"), (90, 748, "Garden chair 2,"),
             (-330, 748, "12 pcs"), (-420, 748, "15.50"), (-520, 748, "186.00")]
    text = text_of([*first, (50, 820, "Made up Ltd", 7)],
                   [(90, 60, "oak, model G2"), *item(80, 3, "1 pc", "99.00", "99.00"), (50, 820, "Made up Ltd", 7)])
    assert record(2, "12 pcs", "15.50", "186.00") in text
    assert record(3, "1 pc", "99.00", "99.00") in text


def test_first_column_without_a_name(text_of):
    text = text_of([(-250, 100, "Men"), (-330, 100, "Women"), (-410, 100, "All"),
                    *(cell for y, town, *n in ((115, "Alcott", "12", "15", "27"), (130, "Brierley", "31", "30", "61"))
                      for cell in ((50, y, town), (-250, y, n[0]), (-330, y, n[1]), (-410, y, n[2])))])
    assert "Alcott | Men: 12 | Women: 15 | All: 27" in text
    assert "Brierley | Men: 31 | Women: 30 | All: 61" in text


def test_one_name_over_three_columns(text_of):
    rows = [(190, 85, "Public"), (400, 85, "Private"), (50, 100, "Year")]
    rows += [(-x, 100, name) for x, name in zip((160, 230, 300, 370, 440, 510), ("Low", "Mid", "High") * 2)]
    for y, year in ((115, 2001), (130, 2002), (145, 2003)):
        rows += [(50, y, str(year)), *((-x, y, f"{year % 10}{x}") for x in (160, 230, 300, 370, 440, 510))]
    text = text_of(rows)
    assert ("Year: 2002 | Public Low: 2160 | Public Mid: 2230 | Public High: 2300"
            " | Private Low: 2370 | Private Mid: 2440 | Private High: 2510") in text


def test_labels_beside_an_address(text_of):
    text = text_of([(50, 100, "Bill to", 9, True), (50, 112, "Invented Clinics Ltd"), (50, 124, "31 Orchard Lane"),
                    (50, 136, "Hollins Green"),
                    *(cell for y, label, value in ((102, "Invoice number", "MF-20418"), (118, "Invoice date", "14 October 2026"),
                                                   (134, "Order reference", "BC-7731"))
                      for cell in ((340, y, label), (-520, y, value)))])
    assert "Invoice number: MF-20418\nInvoice date: 14 October 2026\nOrder reference: BC-7731" in text
    assert "Invented Clinics Ltd 31 Orchard Lane Hollins Green\n" in text


def test_letterhead_beside_a_large_title(text_of):
    text = text_of([(50, 60, "Marlow Supply", 12, True), (50, 72, "8 Quayside Row"), (50, 84, "VAT 000 0000"),
                    (400, 80, "Invoice", 30, True), (50, 200, "Thank you for your order. " * 3)])
    assert "8 Quayside Row" in text and "Marlow Supply" in text


def test_invoices_in_one_file_keep_their_numbers(text_of):
    text = text_of(*([(50, 60, f"Invoice no. INV-2026-080{n}"), (50, 300, f"Text of the invoice for customer {n}."),
                      (50, 820, f"Page {n} of 3", 7)] for n in (1, 2, 3)))
    assert all(text.count(f"INV-2026-080{n}") == 1 for n in (1, 2, 3))
    assert "Page 2" not in text


def test_total_is_not_a_heading(text_of):
    text = text_of([(50, 100, "Total due 1,450.00", 9, True), (50, 130, "Please pay within 30 days of the date above.")])
    assert "H1: Total" not in text


def test_columns_of_text_are_not_a_table(text_of):
    lines = ["the harbour was quiet", "that morning and only", "a few boats had left", "before the fog came in"]
    text = text_of([(x, 100 + 12 * i, line) for x in (50, 230, 410) for i, line in enumerate(lines)])
    assert "|" not in text and "harbour was quiet:" not in text


def test_group_named_only_on_its_first_row(text_of):
    cells = [(x, 100, name) for x, name in ((50, "Emotion"), (170, "Effect"), (270, "d.f."), (350, "p"), (430, "z-value"))]
    y = 120
    for group in ("Sequential", "Prevalent", "Inverse"):
        cells.append((50, y, group))
        for n, effect in enumerate(("A", "P", "E", "A x P")):
            cells += [(170, y, effect), (270, y, str(n + 1)), (350, y, f"<.0{n + 1}"), (430, y, f"-.{n + 2}17")]
            y += 13
    text = text_of(cells)
    assert "Emotion: (Prevalent) | Effect: E | d.f.: 3 | p: <.03 | z-value: -.417" in text


def test_footer_is_not_a_part_of_the_last_row(text_of):
    rows = [cell for n, y in enumerate((720, 745, 770, 795), 1)
            for cell in ((50, y, str(n)), (90, y, f"Garden chair {n}"), (-330, y, f"{n} pcs"), (-420, y, "20.00"),
                         (-520, y, f"{n * 20}.00"))]
    text = text_of([*names_at(700), *rows, (50, 820, "Made up Ltd, Hollins Green", 7), (-520, 820, "Page 1 of 1", 7)])
    assert "Pos: 4 | Description: Garden chair 4 | Quantity: 4 pcs | Price each: 20.00 | Amount: 80.00\n" in text + "\n"


def test_line_between_the_names_and_the_first_row(text_of):
    details = [(50, 140, "Invoice no. 3006", 10, True), (330, 140, "Customer no. 4777", 10, True)]
    text = text_of([*details, *names_at(200), (90, 216, "Contract CON-0285"),
                    *item(245, 1, "4 pcs", "20.00", "80.00"), *item(275, 2, "12 pcs", "15.50", "186.00")])
    assert record(1, "4 pcs", "20.00", "80.00") in text
    assert record(2, "12 pcs", "15.50", "186.00") in text
    assert "Invoice no. 3006:" not in text
