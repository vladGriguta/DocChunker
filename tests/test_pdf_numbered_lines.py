"""A contract with line numbers in the margin, and tables that are hard to read."""

from pathlib import Path

import pytest

from docchunker import DocChunker
from docchunker.processors.pdf_layout import is_running_text, join_in_cell, without_line_numbers

FIXTURE = Path(__file__).parent.parent / "data" / "unittests" / "layout_numbered_lines.pdf"


@pytest.fixture(scope="module")
def text():
    return "\n\n".join(c.text for c in DocChunker(chunk_size=1000).process_document(str(FIXTURE)))


def word(text, x0, top, width=20.0):
    return {"text": text, "x0": x0, "x1": x0 + width, "top": top, "bottom": top + 10}


def test_line_numbers_are_not_in_the_text(text):
    assert ("checks it within ten days of delivery. The Supplier delivers the equipment to the address in "
            "Annex 1, and the Customer checks it") in text
    assert "\n1 " not in text and "\n31 " not in text
    # They are gone from a page with few of them too.
    assert "\n\nSales by quarter:\n" in text
    assert "H1: Revisions" in text


def test_short_titles_and_clauses_stand_alone(text):
    paragraphs = text.split("\n\n")
    assert {f"Article {n}" for n in range(1, 7)} <= set(paragraphs)
    assert "IV.A.1. The first clause ends here." in paragraphs
    assert "IV.A.2. The second clause ends here." in paragraphs


def test_highlighted_words_are_not_a_table(text):
    assert "The amount is in euro and without tax for each delivery." in text


def test_number_broken_in_a_narrow_cell(text):
    assert "Team: North | First: $278,000 | Second: $312,000" in text


def test_table_without_lines_keeps_its_names_on_every_page(text):
    for number in range(40):
        assert f"Revision: R{number:02d} | Author: " in text
        assert f" | Pages: {200 + number}" in text


@pytest.mark.parametrize("first, second, spare, expected", [
    ("$278,00", "0", 14, "$278,000"),
    ("1.250.0", "00 lei", 14, "1.250.0 00 lei"),
    ("1.250.0", "00", 14, "1.250.000"),
    ("$278,00", "0", 60, "$278,00 0"),  # there was room, so these are two values
    ("12.50", "14.00", 14, "12.50 14.00"),
    ("99.0", "96.3", 14, "99.0 96.3"),
    ("2026", "2027", 14, "2026 2027"),
])
def test_only_numbers_that_did_not_fit_are_joined(first, second, spare, expected):
    assert join_in_cell(first, second, spare, digit=6) == expected


def test_numbered_rows_are_not_line_numbers():
    items = [w for i in range(1, 13) for w in (word(str(i), 50, 20 * i, 6), word("Pump", 80, 20 * i))]
    assert without_line_numbers(items, []) == items
    gaps = [w for i in range(1, 13) for w in (word(str(3 * i), 50, 20 * i, 6), word("and", 80, 20 * i))]
    assert without_line_numbers(gaps, []) == gaps


def test_cells_with_room_between_them_are_a_table():
    class Row:
        bbox = (0, 0, 200, 20)
        cells = [(0, 0, 100, 20), (100, 0, 200, 20)]

    class Table:
        rows = [Row]

    assert not is_running_text(Table, [word("Item", 5, 5), word("Price", 105, 5)])
    assert is_running_text(Table, [word("Item", 78, 5), word("Price", 101, 5)])
    # One word that is too long for its cell
    assert not is_running_text(Table, [word("Verwaltungsvorschrift", 5, 5, 110)])
