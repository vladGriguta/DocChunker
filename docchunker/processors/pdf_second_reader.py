"""
A second opinion on the text of a PDF page.

pdfplumber gives positions, fonts and drawn lines, which the layout needs. On
some files it misses text or cannot tell which letters are drawn, without any
error. PDFium, the engine in Chrome, is used to notice that and to fill in the
characters of those pages.
"""

from __future__ import annotations

import ctypes
import threading
from io import BytesIO
from typing import Any, BinaryIO, Union

import pypdfium2
import pypdfium2.raw as raw

from docchunker.processors.pdf_layout import is_unreadable

# PDFium must not be called from two threads at once, by anyone in the process.
# Docling reads PDFs with it too and has a lock for that, so it is shared.
# Freeing a page is also a call: close everything while the lock is held, or
# Python does it later, whenever it collects the object.
try:
    from docling.utils.locks import pypdfium2_lock as PDFIUM_LOCK
except ImportError:
    PDFIUM_LOCK = threading.Lock()
#: What PDFium returns where there is no letter.
_NOTHING = "\0\ufffe\uffff"


def _bytes_or_path(source: Union[str, BinaryIO]) -> Any:
    if isinstance(source, str):
        return source
    source.seek(0)
    return source.read()


def rebuild(source: Union[str, BinaryIO]) -> BytesIO:
    """A damaged PDF written anew. PDFium opens files that others give up on."""
    rebuilt = BytesIO()
    with PDFIUM_LOCK:
        document = pypdfium2.PdfDocument(_bytes_or_path(source))
        try:
            document.save(rebuilt)
        finally:
            document.close()
    return rebuilt


class SecondReader:
    """Reads single pages with PDFium. Never raises: no opinion is None."""

    def __init__(self, source: Union[str, BinaryIO]):
        with PDFIUM_LOCK:
            try:
                self._document: Any = pypdfium2.PdfDocument(_bytes_or_path(source))
            except Exception:
                self._document = None

    def close(self) -> None:
        with PDFIUM_LOCK:
            if self._document is not None:
                self._document.close()

    def missed(self, page: Any, chars: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """Better characters for a page, or None when the ones at hand are fine."""
        if self._document is None or page.rotation:
            return None
        visible = sum(1 for c in chars if c["text"].strip() and not is_unreadable(c["text"]))
        with PDFIUM_LOCK:
            pdf_page = text_page = None
            try:
                pdf_page = self._document[page.page_number - 1]
                text_page = pdf_page.get_textpage()
                text = text_page.get_text_range()
                readable = sum(1 for c in text if not c.isspace() and c not in _NOTHING and not is_unreadable(c))
                missing = readable - visible
                if not readable or visible and (missing < 20 or missing < 0.3 * readable):
                    return None
                return self._chars(text_page, float(page.height))
            except Exception:
                return None
            finally:
                for opened in (text_page, pdf_page):
                    if opened is not None:
                        opened.close()

    @staticmethod
    def _chars(text_page: Any, height: float) -> list[dict[str, Any]]:
        chars = []
        name = ctypes.create_string_buffer(256)
        for index in range(text_page.count_chars()):
            text = chr(raw.FPDFText_GetUnicode(text_page, index))
            if not text.strip() or text in _NOTHING:
                continue
            left, bottom, right, top = text_page.get_charbox(index, loose=True)
            size = raw.FPDFText_GetFontSize(text_page, index)
            raw.FPDFText_GetFontInfo(text_page, index, name, len(name), None)
            chars.append({
                "text": text, "x0": left, "x1": right, "top": height - top, "bottom": height - bottom,
                "doctop": height - top, "size": round(size if size > 1 else top - bottom, 2),
                "fontname": name.value.decode("utf-8", "replace"), "upright": True,
                "height": top - bottom, "width": right - left, "object_type": "char",
            })
        return chars
