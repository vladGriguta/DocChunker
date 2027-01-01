"""Column names above tables that are drawn without lines, as in financial reports. All figures are invented."""

ROWS = [("Northern region", "22,531", "21,224", "19,694"), ("Southern region", "16,905", "15,954", "15,588"),
        ("Overseas", "6,105", "6,054", "5,467"), ("Head office", "5,344", "4,863", "4,581"),
        ("Total depreciation", "50,885", "48,095", "45,330")]


def rows_at(top, rows=ROWS, coloured=False):
    page = []
    for number, (name, *values) in enumerate(rows):
        y = top + 14 * number
        page += [(50, y, name), *((-x, y, value) for x, value in zip((350, 440, 530), values))]
        if coloured and number % 2:
            page += [("box", left, y - 10, right, y + 4) for left, right in ((48, 280), (280, 360), (360, 450), (450, 535))]
    return page


def years_at(y, *years):
    return [(-x, y, year) for x, year in zip((350, 440, 530), years or ("2019", "2018", "2017"))]


def test_every_second_row_is_coloured(text_of):
    text = text_of([*years_at(100), *rows_at(116, coloured=True)])
    for name, *values in ROWS:
        assert f"{name} | 2019: {values[0]} | 2018: {values[1]} | 2017: {values[2]}" in text


def centred(y, *extra):
    """Years in the middle over the sign of the currency and its amount, which closes the strip between them."""
    signs = [(x, 116 + 14 * row, "$") for x in (300, 390, 480) for row in range(len(ROWS))]
    return [(303, y, "2019"), (393, y, "2018"), (483, y, "2017"), *signs, *extra, *rows_at(116)]


def row_of(text, name):
    line = next(line for line in text.splitlines() if line.startswith(name))
    return [cell for cell in line.split(" | ")[1:] if cell.strip(" $")]


def test_sign_of_the_currency_has_its_own_column(text_of):
    assert row_of(text_of(centred(98)), "Overseas") == ["2019: $ 6,105", "2018: $ 6,054", "2017: $ 5,467"]


def test_title_between_the_years_and_the_first_row(text_of):
    text = text_of(centred(86, (50, 102, "Depreciation:")))
    assert row_of(text, "Southern region") == ["2019: $ 16,905", "2018: $ 15,954", "2017: $ 15,588"]
    assert text.count("Depreciation:") == 1


def test_names_over_several_lines(text_of):
    text = text_of(centred(98, (375, 86, "Year ended June 30,")))
    assert row_of(text, "Overseas")[0].endswith("2019: $ 6,105")


def test_a_sentence_above_is_not_a_name(text_of):
    text = text_of([(50, 100, "The table below shows what was written off in each of the last three years."), *rows_at(116)])
    assert "Southern region | 16,905 | 15,954 | 15,588" in text


def test_one_title_over_all_amounts_names_none(text_of):
    text = text_of([(400, 100, "Unaudited"), *rows_at(116)])
    assert "Unaudited:" not in text


def test_a_small_table_of_its_own_stays_one(text_of):
    boxes = [("box", left, 190, right, 204) for left, right in ((48, 280), (280, 360), (360, 450))]
    text = text_of([*years_at(100), *rows_at(116), *boxes, (50, 200, "Rate"), (-350, 200, "4.5"), (-440, 200, "4.1")])
    assert "Total depreciation | 2019: 50,885" in text and "Rate" in text
