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


def test_accounts_keep_one_amount_in_a_cell(text):
    assert "Piano | 1,140.00 | 1,240.00" in text
    assert "Total fixed assets | 1,450.50 | 1,590.00" in text
    assert "Cash in hand | 42.41 | 38.10" in text


def test_names_below_a_chart_are_no_table(text):
    assert "January February March April May" in text


def test_cut_row_below_repeated_names(text):
    assert "Revision: R5 | Change: New pump and Two hoses | Reason: The old one was Noisy in winter | Page: 15" in text
    assert "Revision: R6 | Change: New lamp" in text


def test_one_row_of_names_with_amounts(text):
    assert "Card payments - 48.50 | Cash payments - 12.00 | Refund payments 3.20 | Fee payments 0.00" in text


def test_three_columns_with_lines_at_different_heights(text):
    for side, goods in (("north", "boats"), ("middle", "cranes"), ("south", "ropes")):
        assert " ".join(
            f"The {side} pier takes {goods} on day {day} and the keeper of it writes down"
            f" how many {goods} came and who had sent them." for day in range(1, 6)) in " ".join(text.split())


def test_two_columns_below_one_name(text):
    assert "Pier: North | All of the berths Number: 135 | All of the berths Percent: 53" \
           " | New berths only Number: 61 | New berths only Percent: 48" in text
    assert "Pier: Island | All of the berths Number: 1,205" in text
