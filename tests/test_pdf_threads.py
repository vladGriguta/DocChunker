"""
PDFium crashes Python when two threads call it at once, also when one of them
only frees a page. So every call must be made while the lock is held.
"""

import importlib.util
import sys
import threading
import types
from pathlib import Path

import pypdfium2.raw as raw
import pytest

from docchunker import DocChunker
from docchunker.processors import pdf_second_reader

FILES = Path(__file__).parent.parent / "data" / "unittests"
CLOSING = ["FPDFText_ClosePage", "FPDF_ClosePage", "FPDF_CloseDocument"]


@pytest.fixture
def closed(monkeypatch):
    """Records each object given back to PDFium, and whether the lock was held."""
    calls = []
    for name in CLOSING:
        def close(*args, _name=name, _original=getattr(raw, name)):
            calls.append((_name, pdf_second_reader.PDFIUM_LOCK.locked()))
            return _original(*args)
        monkeypatch.setattr(raw, name, close)
    return calls


def test_everything_is_closed_while_the_lock_is_held(closed):
    DocChunker().process_document(str(FILES / "layout_resume.pdf"))
    assert {name for name, _ in closed} == set(CLOSING)
    assert all(held for _, held in closed), closed


def test_the_document_is_closed_when_reading_fails(closed, monkeypatch):
    def fail(*args):
        raise RuntimeError("broken page")
    monkeypatch.setattr("docchunker.processors.pdf_parser.PdfParser._read_page", fail)
    with pytest.raises(RuntimeError):
        DocChunker().process_document(str(FILES / "layout_resume.pdf"))
    assert closed == [("FPDF_CloseDocument", True)]


def test_the_lock_of_docling_is_shared(monkeypatch):
    locks = types.ModuleType("docling.utils.locks")
    locks.pypdfium2_lock = threading.Lock()
    monkeypatch.setitem(sys.modules, "docling", types.ModuleType("docling"))
    monkeypatch.setitem(sys.modules, "docling.utils", types.ModuleType("docling.utils"))
    monkeypatch.setitem(sys.modules, "docling.utils.locks", locks)
    spec = importlib.util.spec_from_file_location("second_reader_with_docling", pdf_second_reader.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.PDFIUM_LOCK is locks.pypdfium2_lock
