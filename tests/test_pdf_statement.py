"""PDF files laid out like a bank statement: a web page printed to PDF.

Every case here comes from a real statement that 0.5.0 read wrongly. The company
and the bank in the fixture are invented.
"""

from pathlib import Path

import pytest

from docchunker import DocChunker
from docchunker.processors.pdf_layout import Line, body_size, ruled_tables, without_doubles
from docchunker.processors.tables import table_element

STATEMENT = Path(__file__).parent.parent / "data" / "unittests" / "layout_statement.pdf"


@pytest.fixture(scope="module")
def chunks():
    return DocChunker(chunk_size=1000).process_document(str(STATEMENT))


def holding(chunks, text):
    found = [chunk for chunk in chunks if text in chunk.text]
    assert found, f"{text!r} is in no chunk"
    return found


def test_every_transaction_has_its_column_names(chunks):
    text = "\n".join(chunk.text for chunk in chunks)
    assert ("Date: 27 Mar 2025 | TRF | Description: To Anna Example ID: 1111-aaaa | "
            "Money out: 1 450.00 | Money in:  | Balance: 3 810.25") in text
    assert ("Date: 5 Mar 2025 | TOP | Description: From Contoso Ltd ID: 3333-cccc | "
            "Money out:  | Money in: 4 800.00 | Balance: 5 346.65") in text
    assert not any(chunk.metadata["node_type"] == "table_header_only" for chunk in chunks)


def test_first_and_last_rows_without_a_line_are_in_the_table(chunks):
    rows = holding(chunks, "Money out | - 1 536.40")[0].text.splitlines()
    assert "Opening balance | 546.65" in rows
    assert "Closing balance | 3 810.25" in rows
    assert rows[-1] == "Your money is protected up to the legal limit."  # a line of its own


def test_labels_beside_an_address_keep_their_values(chunks):
    details = holding(chunks, "Currency: EUR")[0]
    assert "Account name: Main" in details.text
    assert "Sort code: 00-00-00" in details.text
    assert "12 Harbour Street\n\n" in details.text
    assert details.metadata["headings"][-1] == "NORTHWIND TRADING LTD"


def test_footer_does_not_belong_to_the_section_above_it(chunks):
    (footer,) = holding(chunks, "Report a lost or stolen card")
    assert footer.metadata["headings"] == []
    assert "Sample Square" in footer.text


def test_an_address_is_not_a_heading(chunks):
    names = {name for chunk in chunks for name in chunk.metadata["headings"]}
    assert names == {"Account statement", "NORTHWIND TRADING LTD", "Balance summary",
                     "Transactions from 1 to 31 March 2025"}


def test_footer_columns_are_read_one_after_the_other(chunks):
    text = "\n".join(chunk.text for chunk in chunks)
    assert "registered office is at" in text
    assert "Report a lost or stolen card\n" in text
    assert "+44 20 7946 0000" in text
    assert "card Example Bank" not in text


def letter(text, x0, width, top=100.0):
    return {"text": text, "x0": x0, "x1": x0 + width, "top": top}


def test_narrow_double_letters_stay():
    small = [letter("s", 10.0, 2.2), letter("i", 12.2, 1.0), letter("l", 13.2, 1.0), letter("l", 14.2, 1.0)]
    assert "".join(c["text"] for c in without_doubles(small)) == "sill"


def test_letters_drawn_twice_to_look_bold_count_once():
    bold = [letter("A", 10.0, 7.0), letter("A", 10.4, 7.0), letter("l", 17.0, 3.0), letter("l", 17.4, 3.0)]
    assert "".join(c["text"] for c in without_doubles(bold)) == "Al"


def word(text, x0, top, width):
    return {"text": text, "x0": x0, "x1": x0 + width, "top": top, "bottom": top + 8.0}


def stroke(x0, x1, y):
    return {"x0": x0, "x1": x1, "top": y, "bottom": y + 0.5}


def test_underlined_text_is_not_a_table():
    words, strokes = [], []
    for top in (100.0, 120.0, 140.0):
        words += [word("Chapter", 50, top, 40), word("one", 90.5, top, 40)]
        strokes += [stroke(50, 90, top + 9), stroke(90, 130, top + 9)]
    assert ruled_tables(words, strokes, []) == []


def test_text_across_the_columns_is_not_a_row():
    words = [word("a", 60, 105, 10), word("1", 160, 105, 10), word("sentence", 60, 125, 180), word("b", 60, 145, 10)]
    strokes = [s for y in (100, 120, 140, 160) for s in (stroke(50, 150, y), stroke(150, 250, y))]
    assert ruled_tables(words, strokes, []) == []


def test_small_print_is_not_the_body_when_tables_hold_the_text():
    small = Line(text="x" * 500, x0=0, x1=1, top=0, bottom=1, size=4.5, bold=False, first_word_width=1)
    assert body_size([small]) == 4.5
    assert body_size([small], {7.5: 900}) == 7.5


def test_names_with_amounts_are_not_column_names():
    table = table_element([["Cards - €48.50", "Sent €20.00"], ["Cash €0.00", "Fees - €5.00"]], 0)
    assert table["header"] == []
