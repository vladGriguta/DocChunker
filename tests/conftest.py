import ctypes
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw
import pytest

from docchunker import DocChunker


@pytest.fixture
def sample_docx_path():
    return Path(__file__).parent.parent / "data" / "samples" / "complex_document.docx"


WIDTH, HEIGHT = 595, 842


def make_pdf(path, pages):
    """``pages`` hold (x, y from the top, text[, size[, bold]]); a negative x is a right edge.
    ("box", left, top, right, bottom) colours a part of the page."""
    pdf = pdfium.PdfDocument.new()
    for texts in pages:
        page = pdf.new_page(WIDTH, HEIGHT)
        for _, left, top, right, bottom in (item for item in texts if item[0] == "box"):
            box_object = raw.FPDFPageObj_CreateNewRect(left, HEIGHT - bottom, right - left, bottom - top)
            raw.FPDFPageObj_SetFillColor(box_object, 204, 238, 255, 255)
            raw.FPDFPath_SetDrawMode(box_object, 1, 0)
            raw.FPDFPage_InsertObject(page, box_object)
        for x, y, text, *style in (item for item in texts if item[0] != "box"):
            size, bold = [*style, *(9, False)[len(style):]]
            text_object = raw.FPDFPageObj_NewTextObj(pdf, b"Helvetica-Bold" if bold else b"Helvetica", size)
            encoded = (text + "\0").encode("utf-16-le")
            raw.FPDFText_SetText(text_object, ctypes.cast(encoded, ctypes.POINTER(ctypes.c_ushort)))
            if x < 0:
                box = [ctypes.c_float() for _ in range(4)]
                raw.FPDFPageObj_GetBounds(text_object, *box)
                x = -x - box[2].value
            raw.FPDFPageObj_Transform(text_object, 1, 0, 0, 1, x, HEIGHT - y)
            raw.FPDFPage_InsertObject(page, text_object)
        page.gen_content()
    pdf.save(path)


@pytest.fixture
def text_of(tmp_path):
    def convert(*pages):
        path = tmp_path / "made.pdf"
        make_pdf(path, pages)
        return "\n".join(chunk.text for chunk in DocChunker(chunk_size=1000).process_document(str(path)))
    return convert
