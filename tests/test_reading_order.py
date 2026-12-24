import pytest

from docchunker.utils.text_utils import reading_order


@pytest.mark.parametrize("on_page, read", [
    ("Plain text (2024), 12%", "Plain text (2024), 12%"),
    ("םולש", "שלום"),
    ("(םימולהי אלל) היישעת", "תעשייה (ללא יהלומים)"),
    (")םימולהי אלל( היישעת", "תעשייה (ללא יהלומים)"),
    ("2014 תנש", "שנת 2014"),
    ("-4.3 יוניבו רחסמ", "מסחר ובינוי -4.3"),
    ("Word תנכות", "תוכנת Word"),
    ("the word םולש means peace", "the word שלום means peace"),
])
def test_right_to_left_text_is_read_from_the_right(on_page, read):
    assert reading_order(on_page) == read
