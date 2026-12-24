"""Tables that lack some of their lines, and pages turned on their side."""

from pathlib import Path

import pytest

from docchunker import DocChunker

FIXTURE = Path(__file__).parent.parent / "data" / "unittests" / "layout_few_lines.pdf"


@pytest.fixture(scope="module")
def texts():
    return [c.text for c in DocChunker(chunk_size=1000).process_document(str(FIXTURE))]


def test_names_written_up_the_page_and_no_lines_between_rows(texts):
    assert "District: Eastmoor | Population (thousands): 15 | Rice (tonnes): 350 | Surplus (tonnes): 130" in texts[0]


def test_no_lines_between_columns_below_the_names(texts):
    assert "Country: Germany | 2023 Tests: 123 | 2023 Positive: 0.8 | 2024 Tests: 290 | 2024 Positive: 0.7" in texts[1]


def test_no_lines_on_the_left_and_right(texts):
    assert "Year: 2000 | Finland: 5.0 | Sweden: 4.5 | Norway: 3.2" in texts[2]


def test_names_beside_the_grid_and_totals_below_it(texts):
    assert "\nBrierley | Voters: 923 | Yes: 393 | No: 40\n" in texts[3]
    assert "\nTotals | Voters: 4124 | Yes: 1604 | No: 181" in texts[3]


def test_sideways_page(texts):
    assert "State: Tamil Nadu | Men: 2134 | Women: 2858" in texts[4]


def test_name_that_covers_several_rows(texts):
    assert "Department: Clothing | Region: North | First half: 134 | Second half: 343" in texts[5]
    assert "Department: (Clothing) | Region: East | First half: 76 | Second half: 193" in texts[5]


def test_title_stays_with_its_table(texts):
    titles = ["Harvest by district", "Samples by country", "Growth in percent", "Votes by town",
              "Coverage by state", "Sales by region"]
    assert [text.split("\n")[0] for text in texts] == titles
