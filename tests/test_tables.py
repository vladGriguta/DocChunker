"""Which rows of a table are names and which are values.

A wrong guess gives every value a wrong label, which is worse than no label.
"""

import pytest

from docchunker.processors.document_chunker import DocumentChunker
from docchunker.processors.tables import MergedCell, is_value, table_element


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


def price_list(first: list[str], second: list[str]) -> list:
    return [first, second, ["Europe", "Team", "101", "601"], ["Europe", "Business", "102", "602"]]


def test_second_row_of_names_that_the_file_does_not_mark():
    price = ["Region", "Plan", "Price", MergedCell("Price")]
    expected = "Region: Europe | Plan: Team | Price Monthly: 101 | Price Annual: 601"
    # The first two cells run over both rows, or are empty in one of them.
    assert expected in lines(price_list(price, ["Region", "Plan", "Monthly", "Annual"]))
    assert expected in lines(price_list(price, ["", "", "Monthly", "Annual"]))
    assert expected in lines(price_list(price, ["Region", "Plan", "Monthly", "Annual"]), header_rows=1)


def test_first_record_is_not_taken_for_a_second_row_of_names():
    contact = ["Name", "Contact", MergedCell("Contact")]
    rows = [contact, ["Ada", "ada@example.com", "London"], ["Ben", "ben@example.com", "Paris"]]
    assert lines(rows)[0].startswith("Name: Ada | Contact: ada@example.com")
    values = [["Device", "Room", MergedCell("Room")], ["", "Temperature: 22", "Pressure: 3"], ["A", "1", "2"]]
    assert "Room: Temperature: 22" in lines(values)[0]


def test_group_written_only_on_its_first_row():
    rows = [["Region", "Plan", "Price"], ["Europe", "Team", "101"], ["", "Business", "102"],
            ["", "Trial", "103"], ["Japan", "Team", "201"], ["", "Business", "202"], ["", "Trial", "203"]]
    assert "Region: (Europe) | Plan: Trial | Price: 103" in lines(rows)
    assert "Region: (Japan) | Plan: Business | Price: 202" in lines(rows)


def test_empty_first_cell_stays_empty_when_it_may_mean_no_value():
    totals = [["Item", "Note", "Price"], ["Pump", "new", "90"], ["Valve", "old", "80"], ["", "", "170"],
              ["", "tax", "30"]]
    assert "Item:  | Note: tax | Price: 30" in lines(totals)
    answers = [["Done", "Task", "Days"], ["yes", "Plan", "1"], ["", "Build", "2"], ["yes", "Test", "3"],
               ["", "Ship", "4"], ["", "Rest", "5"]]
    assert "Done:  | Task: Ship | Days: 4" in lines(answers)


def test_name_of_a_group_across_the_table_is_repeated():
    rows = [["Plan", "Price"], *[row for region in ("Europe", "Japan") for row in
                                 (across(region, 2), *[[f"Plan {i}", str(i)] for i in range(20)])]]
    for overlap in (0, 1):
        chunks = DocumentChunker(120, overlap).apply([table_element(rows, 0)], "doc")
        texts = [chunk.text.splitlines() for chunk in chunks]
        assert all(len(chunk.text) <= 120 for chunk in chunks)
        assert all(text[0] in ("Europe", "Japan") for text in texts)
        assert all(text[-1] not in ("Europe", "Japan") for text in texts)
        assert sum(text[0] == "Japan" for text in texts) > 2


def test_note_across_the_table_is_not_a_group():
    rows = [["Plan", "Price"], across("Prices without tax.", 2), *[[f"Plan {i}", str(i)] for i in range(20)]]
    assert lines(rows, size=100).count("Prices without tax.") == 1


def test_three_rows_of_names():
    group, party = MergedCell("State"), MergedCell("Governor")
    element = table_element([
        ["", "State", group, "County"], ["", "Governor", party, "Clerk"], ["", "Ann Lee", "Bo Fox", "Cy Day"],
        ["Alcott", "55", "26", "47"], ["Denby", "40", "23", "45"]], 0)
    assert element["header"] == ["", "State Governor Ann Lee", "State Governor Bo Fox", "County Clerk Cy Day"]
    assert len(element["data_rows"]) == 2


def test_long_names_above_short_values():
    long = "Total requirement for the year, with seeds, feed and wastage (thousand tonnes)"
    rows = [["District", long], ["Alcott", "3.5"], ["Denby", "2.3"]]
    assert table_element(rows, 0)["header"] == ["District", long]


def test_a_single_row_of_values_has_no_names():
    assert table_element([["", "6"]], 0)["header"] == []


def test_names_stay_when_there_are_no_results():
    chunks = DocumentChunker(chunk_size=1000).apply([table_element(
        [["Claim", "Date", "Status"], ["No results", MergedCell("No results"), MergedCell("No results")]], 0)], "x")
    assert [c.text for c in chunks] == ["Table Header: Claim | Date | Status\nNo results"]


@pytest.mark.parametrize("text", ["<0.001", "4.79±0.37", "0.35**", "(1.68, 4.72)", "12 (4.7)", ".42", "−92"])
def test_numbers_as_papers_write_them(text):
    assert is_value(text)


@pytest.mark.parametrize("text", ["Total (2)", "Table 3*", "p < 0.05", "Grade 4"])
def test_names_with_numbers_are_not_values(text):
    assert not is_value(text)


def test_empty_merged_cell_beside_a_name_above_several_columns():
    rows = [["", MergedCell(""), "Symptoms", MergedCell("Symptoms")], ["", "", "Sleep", "Fatigue"],
            ["Model 1", "Low", "2.8", "1.9"], ["", "Middle", "1.4", "ref"], ["Model 2", "Low", "1.6", "0.9"]]
    assert table_element(rows, 0)["header"] == ["", "", "Symptoms Sleep", "Symptoms Fatigue"]


def test_first_row_of_amounts_is_no_header_when_only_it_has_signs():
    rows = [["Interest", "$", "1,520", "$", "980"], ["Rent", "", "410", "", "395"], ["Travel", "", "75", "", "—"]]
    assert table_element(rows, 0)["header"] == []


def test_a_dash_in_the_first_row_does_not_make_it_a_header():
    rows = [["Acquisitions", "4.4", "—"], ["Settlements", "(0.4)", "(11.2)"], ["Balance", "4.0", "(11.2)"]]
    assert table_element(rows, 0)["header"] == []


def test_years_above_amounts_stay_the_header():
    rows = [["", "2025", "2024"], ["Rent", "410", "395"], ["Travel", "75", "60"]]
    assert table_element(rows, 0)["header"] == ["", "2025", "2024"]
