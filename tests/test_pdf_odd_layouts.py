"""Cards, rows cut by a page break, coloured cells and tables without lines below the names."""

from pathlib import Path

import pytest

from docchunker import DocChunker

FIXTURE = Path(__file__).parent.parent / "data" / "unittests" / "layout_odd.pdf"


@pytest.fixture(scope="module")
def text():
    return "\n".join(c.text for c in DocChunker(chunk_size=1000).process_document(str(FIXTURE)))


def test_a_card_is_one_row(text):
    assert "1 M-101 | Name : Ann Lee | Parent's Name : Bo Lee | Town : Hull" in text.replace("\u2019", "'")
    assert "6 M-106 | Name : Liz May | Partner's Name : Max May | Town : York" in text.replace("\u2019", "'")


def test_row_cut_in_two_columns_by_a_page_break(text):
    assert "Order: A-5 | Goods: Paper of kind 5 A4 and A3 sheets | Remarks: Leave with shop 5 North gate only" in text
    assert "Order: B-0 | Goods: Ink of kind 0 | Remarks: Call shop 0" in text


def test_background_of_the_text_is_no_cell(text):
    assert "Article: Lamp with a clip | In stock: 14 | Shelf: B-2" in text
    assert "Article: Desk of light oak | In stock: 3 | Shelf: C-9" in text


def test_lines_around_the_names_only(text):
    assert "Number: T-1 | Posted: 01/03/2026 | Payee: North Rail | Description: Travel of staff Hull to York" \
           " | Amount: 20.50" in text


def test_text_wider_than_its_column(text):
    assert "Description: Travel of staff York to Leeds and Hull, with a stop in Selby for a visit | Amount: 21.50" in text
