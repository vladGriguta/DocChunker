"""Which rows of a table are names and which are values.

A wrong guess gives every value a wrong label, which is worse than no label.
"""

from docchunker.processors.document_chunker import DocumentChunker
from docchunker.processors.tables import MergedCell, table_element


def lines(rows: list, header_rows: int = 0, size: int = 1000) -> list[str]:
    chunks = DocumentChunker(size).apply([table_element(rows, 0, header_rows)], "doc")
    return [line for chunk in chunks for line in chunk.text.splitlines()]


def across(text: str, columns: int) -> list[str]:
    return [text, *[MergedCell(text)] * (columns - 1)]


def test_ordinary_table():
    assert lines([["Item", "Price"], ["Pump", "90 lei"]]) == ["Item: Pump | Price: 90 lei"]


def test_title_row_is_repeated_above_the_real_names():
    rows = [across("Payments in 2027", 2), ["Month", "Amount"], *[[f"Month {i}", str(i)] for i in range(1, 13)]]
    result = lines(rows, size=120)
    assert result.count("Payments in 2027") > 1
    assert "Month: Month 7 | Amount: 7" in result
    assert not any("Payments in 2027:" in line for line in result)


def test_table_without_names():
    assert lines([["1", "Pump", "90 lei"], ["2", "Valve", "80 lei"]]) == ["1 | Pump | 90 lei", "2 | Valve | 80 lei"]


def test_years_and_ranges_are_names():
    assert lines([["Year", "2026", "2027"], ["Revenue", "100", "120"]]) == ["Year: Revenue | 2026: 100 | 2027: 120"]
    assert lines([["Age", "0-18", "18-65"], ["Men", "12", "34"]]) == ["Age: Men | 0-18: 12 | 18-65: 34"]


def test_contract_in_two_languages_side_by_side():
    """Its first row is a clause, not a name to repeat in front of every other clause."""
    left, right = "Prestatorul livrează serviciile descrise în Anexa A.", "The Supplier provides the services described in Annex A to the Customer."
    assert lines([[left, right], ["Durata este de un an.", "The term is one year."]]) == [
        f"{left} | {right}", "Durata este de un an. | The term is one year."]


def test_form_with_labels_on_the_left():
    rows = [["Name:", "Alfa SRL"], ["Tax number:", "RO123"], ["City:", "Cluj-Napoca"]]
    assert lines(rows) == ["Name: Alfa SRL", "Tax number: RO123", "City: Cluj-Napoca"]


def test_header_of_two_marked_rows():
    rows = [["Item", *across("Price", 2)], ["", "net", "gross"], ["Pump", "90", "107"]]
    assert lines(rows, header_rows=2) == ["Item: Pump | Price net: 90 | Price gross: 107"]


def test_one_value_for_several_columns():
    rows = [["Room", "January", "February"], ["A1", *across("closed", 2)]]
    assert lines(rows) == ["Room: A1 | January / February: closed"]


def test_subtitle_and_total_inside_a_table():
    rows = [["No.", "Name", "Price"], across("Chapter I", 3), ["1", "Cable", "20"], [*across("Total", 2), "20"]]
    assert lines(rows) == ["Chapter I", "No.: 1 | Name: Cable | Price: 20", "Total | Price: 20"]
