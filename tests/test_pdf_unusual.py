"""PDF pages that are drawn in ways that trip text extraction.

The pages are written here operator by operator, because no office program makes
these cases on demand.
"""

import math
import warnings

import pdfplumber
import pytest

from docchunker import DocChunker

PARAGRAPH = [
    "Chiriasul plateste chiria lunar, pana la data de 5 a fiecarei luni, prin",
    "virament bancar. Pentru fiecare zi de intarziere se percep penalitati de",
    "0,1% din suma datorata, fara sa depaseasca valoarea acesteia. Proprietarul",
    "poate rezilia contractul daca plata intarzie mai mult de 60 de zile.",
]


def show(x: float, y: float, text: str, size: float = 11, angle: float = 0, font: str = "F1") -> str:
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    shown = text if text.startswith("<") else f"({text})"
    return f"BT /{font} {size} Tf {c:.4f} {s:.4f} {-s:.4f} {c:.4f} {x} {y} Tm {shown} Tj ET"


def paragraph(y: float = 700) -> list[str]:
    return [show(60, y - 14 * i, line) for i, line in enumerate(PARAGRAPH)]


def grid(xs: list[float], ys: list[float]) -> list[str]:
    return [f"{x} {min(ys)} m {x} {max(ys)} l S" for x in xs] + [f"{min(xs)} {y} m {max(xs)} {y} l S" for y in ys]


def pdf(*pages: list[str]) -> bytes:
    """A PDF from drawing operators. F1 is Helvetica; F2 does not say which
    letters it draws."""
    kids = " ".join(f"{6 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        "<< /Type /Font /Subtype /Type0 /BaseFont /Unknown /Encoding /Identity-H /DescendantFonts [5 0 R] >>",
        "<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Unknown /DW 500 "
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
        "/FontDescriptor << /Type /FontDescriptor /FontName /Unknown /Flags 4 /FontBBox [0 -200 1000 900] "
        "/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >> >>",
    ]
    for i, operators in enumerate(pages):
        stream = "\n".join(operators)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {7 + 2 * i} 0 R "
                       "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out, offsets = "%PDF-1.4\n", []
    for number, content in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{content}\nendobj\n"
    table = "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += (f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}"
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF")
    return out.encode("latin-1")


def text_of(*pages: list[str]) -> str:
    return "\n".join(c.text for c in DocChunker().process_document_bytes(pdf(*pages), "pdf"))


class TestSlantedText:
    def test_watermark_does_not_fall_between_the_lines(self):
        """pdfplumber puts its letters one by one between those of the clause."""
        assert text_of([show(150, 560, "CONFIDENTIAL", 60, 45), *paragraph()]) == \
            " ".join(PARAGRAPH) + "\n\nCONFIDENTIAL"

    def test_watermark_on_every_page_is_kept_once(self):
        page = [show(150, 560, "COPIE CONFORMA", 50, 45), *paragraph()]
        assert text_of(page, page, page).count("COPIE CONFORMA") == 1

    def test_paragraph_goes_on_behind_a_watermark(self):
        """From one page to the next."""
        first = [show(150, 560, "DRAFT", 60, 45), *paragraph(100)[:2]]
        second = [show(150, 560, "DRAFT", 60, 45), *paragraph(828)[2:]]
        assert " ".join(PARAGRAPH) in text_of(first, second)


class TestDrawings:
    def test_a_chart_is_not_a_table(self):
        """pdfplumber sees a grid of cells where bars and lines cross."""
        ticks = [show(40, 200 + 20 * i, str(10 * i), 7) for i in range(15)]
        bars = [f"{70 + 12 * i} {200 + 7 * i} 8 {13 + 7 * i} re S" for i in range(30)]
        lines = [f"60 {200 + 20 * i} m 440 {200 + 20 * i} l S" for i in range(15)]
        text = text_of([show(60, 520, "Vanzari pe luna", 16), *ticks, *bars, *lines])
        assert "Vanzari pe luna" in text
        assert len(text) < 200

    def test_letters_printed_twice_to_look_bold(self):
        """pdfplumber returns both copies, also inside tables."""
        rows = [("Produs", "Pret"), ("Pompa", "4500 lei"), ("Filtru", "120 lei")]
        cells = []
        for i, row in enumerate(rows):
            for x, value in zip((66, 206), row):
                cells += [show(x, 686 - 20 * i, value), show(x + 0.3, 686 - 20 * i, value)]
        assert text_of([*grid([60, 200, 340], [700, 680, 660, 640]), *cells]) == \
            "Produs: Pompa | Pret: 4500 lei\nProdus: Filtru | Pret: 120 lei"

    def test_large_title_above_small_print(self):
        """Lines are told apart although their letters overlap in height."""
        text = text_of([show(60, 700, "Contract de inchiriere", 30), show(60, 692, "Nr. 12 din 2027", 7), *paragraph(640)])
        assert "Contract de inchiriere" in text
        assert "Nr. 12 din 2027" in text


class TestUnknownLetters:
    GARBLED = [show(60, 500 - 14 * i, "<" + "00010002000300040005" * 8 + ">", font="F2") for i in range(12)]

    def test_page_is_reported(self):
        with pytest.warns(UserWarning, match=r"text on page\(s\) 2 cannot be decoded"):
            text = "\n".join(c.text for c in DocChunker().process_document_bytes(pdf(paragraph(), self.GARBLED), "pdf"))
        assert "cid" not in text
        assert text.count("\ufffd") <= len(self.GARBLED)

    def test_unknown_sign_in_front_of_a_line_is_a_bullet(self):
        items = ["Paine alba", "Lapte integral", "Oua de tara"]
        text = text_of([show(60, 730, "Lista de cumparaturi:")] + [
            operator for i, item in enumerate(items)
            for operator in (show(60, 700 - 16 * i, "<0078>", font="F2"), show(78, 700 - 16 * i, item))])
        assert text == "Lista de cumparaturi:\n- Paine alba\n- Lapte integral\n- Oua de tara"


class TestSecondReader:
    """PDFium steps in where pdfplumber sees no text, or fails."""

    def test_missed_text_is_filled_in(self, monkeypatch):
        expected = text_of(paragraph())
        monkeypatch.setattr(pdfplumber.page.Page, "chars", property(lambda page: []))
        assert text_of(paragraph()) == expected

    def test_page_that_fails_is_read_all_the_same(self, monkeypatch):
        expected = text_of(paragraph())

        def broken(page):
            raise RuntimeError("Unsupported filter")
        monkeypatch.setattr(pdfplumber.page.Page, "chars", property(broken))
        assert text_of(paragraph()) == expected

    def test_page_that_nothing_can_read_is_reported(self, monkeypatch):
        def broken(page):
            raise RuntimeError("Unsupported filter")
        monkeypatch.setattr(pdfplumber.page.Page, "chars", property(broken))
        with pytest.warns(UserWarning, match=r"Page\(s\) 1 of 1 could not be read"):
            assert DocChunker().process_document_bytes(pdf([]), "pdf") == []

    def test_file_that_seems_to_have_no_pages(self, monkeypatch):
        real, calls = pdfplumber.open, []

        def first_time_empty(source, *args, **kwargs):
            document = real(source, *args, **kwargs)
            calls.append(source)
            if len(calls) == 1:
                document._pages = []
            return document
        monkeypatch.setattr(pdfplumber, "open", first_time_empty)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert text_of(paragraph()) == " ".join(PARAGRAPH)
        assert len(calls) == 2
