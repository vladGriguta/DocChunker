"""PDF files laid out like a CV: labels beside text, stretched lines, bold leads.

Every case here comes from a real CV that 0.5.0 first read wrongly. The person
in the fixture is invented.
"""

from pathlib import Path

import pytest

from docchunker import DocChunker
from docchunker.processors.pdf_layout import (
    Line,
    Paragraph,
    join_lines,
    open_tables,
    rarely_hyphenates,
    reading_regions,
    same_paragraph,
)

RESUME = Path(__file__).parent.parent / "data" / "unittests" / "layout_resume.pdf"


def words(text: str, top: float, x: float = 50.0, gap: float = 3.0, to: float | None = None) -> list[dict]:
    """The words of one line, 5 points per letter, optionally stretched to an edge."""
    parts = text.split()
    if to is not None:
        gap = (to - x - 5.0 * sum(map(len, parts))) / (len(parts) - 1)
    out = []
    for part in parts:
        out.append({"text": part, "x0": x, "x1": x + 5.0 * len(part), "top": top, "bottom": top + 11.0})
        x += 5.0 * len(part) + gap
    return out


def line(text: str, top: float, **options) -> Line:
    settings = {"x0": 50.0, "x1": 550.0, "size": 11.0, "bold": False, "first_word_width": 25.0,
                "column_left": 50.0, "column_right": 550.0, **options}
    return Line(text=text, top=top, bottom=top + 11.0, **settings)


class TestResume:
    @pytest.fixture(scope="class")
    def chunks(self):
        return DocChunker().process_document(RESUME)

    def test_section_and_job_are_separate_headings(self, chunks):
        headings = {tuple(c.metadata["headings"]) for c in chunks}
        for job in ("Aug 2025-Present Platform Engineer, Self-employed, Remote",
                    "Jul 2023-Aug 2025 Software Engineer, Exemplu Bank, Cluj, Romania",
                    "Jan 2022-Jul 2023 Data Engineer, Sample Maps, Cluj, Romania",
                    "Oct 2020-Dec 2021 Data Analyst, Test Works, Leeds, UK"):
            assert ("Ana Exemplu", "Work Experience", job) in headings

    def test_each_job_keeps_its_own_projects(self, chunks):
        for number, dates in enumerate(("Aug 2025", "Jul 2023", "Jan 2022", "Oct 2020"), 1):
            (chunk,) = (c for c in chunks if f"projects of job {number}:" in c.text)
            assert chunk.metadata["headings"][-1].startswith(dates)

    def test_certificates_stay_under_their_own_title(self, chunks):
        (chunk,) = (c for c in chunks if "Sample Cloud Fundamentals" in c.text)
        assert chunk.metadata["headings"] == ["Ana Exemplu", "Training and Qualifications"]
        assert "Jan 2024 Sample Cloud Fundamentals" in chunk.text.splitlines()

    def test_text_beside_a_label_goes_on_below_it(self, chunks):
        assert any("2015-2019 University of Examples BSc Mathematics, First Class Honours" in c.text for c in chunks)


class TestStretchedLines:
    stretched = words("redesigned the evaluation around real data and the findings", 100, to=550)

    def test_wide_spaces_do_not_make_a_table(self):
        page = self.stretched + words("changed the plan.", 114)
        assert open_tables(page) == []

    def test_a_table_is_still_a_table(self):
        page = [w for i in range(4) for x, t in ((50, f"P{i}"), (200, "Pump"), (400, f"{i}0")) for w in words(t, 100 + 14 * i, x)]
        (table,) = open_tables(page)
        assert table["columns"] == 3 and len(table["rows"]) == 4


class TestLabelsAreNotColumns:
    text = "Runs the systems that every other team in the company relies on for daily work and reports"

    def test_dates_in_front_of_titles_spread_over_a_page(self):
        page, top = [], 0
        for _ in range(4):
            page += words("Jan-Feb 2022", top) + words("Data Engineer, Sample Maps", top, 200)
            for _ in range(3):
                top += 14
                page += words(self.text, top)
            top += 20
        assert len(reading_regions(page)) == 1

    def test_dates_in_front_of_titles_line_after_line(self):
        page = [w for i in range(6) for w in
                words("Jan-Feb 2022", 14 * i) + words("Data Engineer, Sample Maps, Cluj, Romania", 14 * i, 200)]
        assert len(reading_regions(page)) == 1

    def test_two_columns_of_running_text(self):
        page = [w for i in range(6) for w in
                words("and the other teams build on this", 14 * i) + words("which every person in here can read", 14 * i, 300)]
        assert len(reading_regions(page)) == 2


class TestSameParagraph:
    def goes_on(self, first: Line, second: Line) -> bool:
        return same_paragraph(Paragraph([first], first.text), second, False, {11.0: 14.0})

    def test_mostly_bold_first_line(self):
        first = line("Ticket pipeline (owner and technical lead): multi-stage", 0, bold=True, starts_bold=True)
        assert self.goes_on(first, line("pipeline that takes a request", 14))

    def test_bold_title_above_text(self):
        first = line("Everything about the pipeline", 0, bold=True, starts_bold=True, ends_bold=True)
        assert not self.goes_on(first, line("It takes a request", 14))

    def test_two_bold_titles_with_room_on_the_first(self):
        bold = {"bold": True, "starts_bold": True, "ends_bold": True}
        assert not self.goes_on(line("Work Experience", 0, x1=130.0, **bold), line("Aug 2025", 14, x1=400.0, **bold))

    def test_centred_title_over_two_lines(self):
        bold = {"bold": True, "starts_bold": True, "ends_bold": True}
        assert self.goes_on(line("SERVICES", 0, x0=250.0, x1=350.0, **bold), line("AGREEMENT", 14, x0=240.0, x1=360.0, **bold))

    def test_short_line_of_a_justified_paragraph_ends_it(self):
        assert not self.goes_on(line("the end", 0, x1=540.0, justified=True), line("Another one", 14))


class TestHyphens:
    def test_capitals_keep_theirs(self):
        assert join_lines("prompts for LLM-", "powered automation") == "prompts for LLM-powered automation"

    def test_document_that_does_not_break_words(self):
        lines = [line("ordinary text", 14 * i) for i in range(40)] + [line("a moving-", 560)]
        assert rarely_hyphenates(lines)
        assert join_lines("a moving-", "target", keep_hyphens=True) == "a moving-target"

    def test_document_that_does(self):
        lines = [line("ordinary text", 14 * i) for i in range(30)] + [line("the lan-", 14 * i) for i in range(5)]
        assert not rarely_hyphenates(lines)
        assert join_lines("the lan-", "guage") == "the language"
