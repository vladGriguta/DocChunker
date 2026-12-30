"""The LightRAG engine and chunker. Skipped without LightRAG, which needs Python 3.11."""

import asyncio
import shutil
from importlib.metadata import entry_points
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("lightrag.chunker.registry")

from lightrag.chunker.plugins import load_and_resolve_chunker
from lightrag.parser.base import ParseContext
from lightrag.parser.debug import build_debug_rag
from lightrag.parser.plugins import load_third_party_parsers
from lightrag.parser.registry import get_parser
from lightrag.utils import Tokenizer

from docchunker import DocChunker

FILES = Path(__file__).parent.parent / "data"


class _Characters:
    """Every character is a token, so the test downloads no tokenizer."""

    def encode(self, text: str) -> list[int]:
        return [ord(character) for character in text]

    def decode(self, tokens: list[int]) -> str:
        return "".join(map(chr, tokens))


def _parse(path: Path):
    load_third_party_parsers(force=True)
    context = ParseContext(build_debug_rag(), "doc-1", str(path), {"file_path": str(path)})
    return asyncio.run(get_parser("docchunker").parse(context))


def _chunk(text: str, engine: "str | None", limit: int = 5000) -> list[str]:
    chunker = load_and_resolve_chunker("docchunker")
    context = SimpleNamespace(parse_engine=engine)
    rows = asyncio.run(chunker(Tokenizer("characters", _Characters()), text, None, False, 0, limit, context=context))
    return [row["content"] for row in rows]


def test_lightrag_finds_both_parts() -> None:
    assert "docchunker" in {entry.name for entry in entry_points(group="lightrag.parsers")}
    assert "docchunker" in {entry.name for entry in entry_points(group="lightrag.chunkers")}


@pytest.mark.parametrize("name", ["samples/complex_document.docx", "unittests/layout_long_table.pdf"])
def test_chunks_arrive_as_docchunker_cut_them(name: str, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DOCCHUNKER_CHUNK_SIZE", "600")
    path = Path(shutil.copy(FILES / name, tmp_path))
    expected = [chunk.text.strip() for chunk in DocChunker(chunk_size=600).process_document(path)]

    result = _parse(path)
    assert len(expected) > 1
    assert _chunk(result.content, "docchunker") == expected
    assert _chunk(result.content, "docchunker(size=600)") == expected


def test_a_chunk_over_the_limit_is_cut_again(tmp_path: Path) -> None:
    result = _parse(Path(shutil.copy(FILES / "samples/complex_document.docx", tmp_path)))
    assert max(len(text) for text in _chunk(result.content, "docchunker", limit=50)) <= 50


def test_other_engines_are_cut_by_size() -> None:
    text = "one <!-- chunk --> two"
    assert _chunk(text, "legacy") == _chunk(text, None) == [text]


def test_a_file_without_text_fails(tmp_path: Path) -> None:
    docx = pytest.importorskip("docx")
    docx.Document().save(str(tmp_path / "empty.docx"))
    with pytest.raises(ValueError, match="OCR"):
        _parse(tmp_path / "empty.docx")
