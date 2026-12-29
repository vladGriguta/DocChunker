"""The MCP server, called as an assistant calls it."""

import asyncio
import os
import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp", reason="the MCP package needs Python 3.11")

from mcp import Client, StdioServerParameters  # noqa: E402

from docchunker import DocChunker, mcp_server  # noqa: E402

ROOT = Path(__file__).parent.parent
WORD = ROOT / "data" / "samples" / "complex_document.docx"
FIXTURES = ROOT / "data" / "unittests"


def call(tool: str, target: object = mcp_server.server, **arguments: object) -> tuple[str, bool]:
    async def run() -> tuple[str, bool]:
        async with Client(target) as client:
            result = await client.call_tool(tool, arguments)
            return "\n".join(block.text for block in result.content), bool(result.is_error)
    return asyncio.run(run())


def test_it_starts_from_the_command_line() -> None:
    process = StdioServerParameters(command=sys.executable, args=["-m", "docchunker", "mcp"])
    text, failed = call("outline", process, path=str(WORD))
    assert not failed
    assert "Introduction [passage" in text


def test_tools_say_that_they_only_read() -> None:
    async def tools() -> list:
        async with Client(mcp_server.server) as client:
            return (await client.list_tools()).tools
    listed = asyncio.run(tools())
    assert {tool.name for tool in listed} == {"outline", "search", "read"}
    assert all(tool.annotations.read_only_hint for tool in listed)


def test_outline_points_at_the_passage_where_a_section_starts() -> None:
    chunks = DocChunker().process_document(WORD)
    first = next(n for n, c in enumerate(chunks, 1) if c.metadata["headings"][-1:] == ["Conclusion"])
    assert f"Conclusion [passage {first}]" in call("outline", path=str(WORD))[0]
    assert chunks[first - 1].text in call("read", path=str(WORD), start=first, count=1)[0]


def test_search_in_a_folder_names_the_file_and_what_was_not_read() -> None:
    text, failed = call("search", path=str(FIXTURES), query="timpul de munca", limit=2)
    assert not failed
    assert text.startswith("[layout_running_text.")
    assert "password.pdf: This PDF is password protected" in text
    assert "layout_scanned_page.pdf: No text on page(s) 2" in text


def test_search_without_a_match_says_so() -> None:
    text, failed = call("search", path=str(WORD), query="zyxwv")
    assert not failed and text.startswith("None of these words")


def test_read_goes_through_a_document_without_a_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server, "MAX_CHARS", 3000)
    chunks = DocChunker().process_document(WORD)
    seen, start = "", 1
    for _ in range(len(chunks)):
        text, _failed = call("read", path=str(WORD), start=start, count=100)
        seen += text
        if "[End of the document.]" in text:
            break
        start = int(text.rsplit("Continue from passage ", 1)[1].split()[0])
    assert all(f"[passage {number}]\n{chunk.text}" in seen for number, chunk in enumerate(chunks, 1))


def test_a_changed_file_is_read_again(tmp_path: Path) -> None:
    path = tmp_path / "file.docx"
    shutil.copy(WORD, path)
    before = call("outline", path=str(path))[0]
    shutil.copy(FIXTURES / "nested_lists.docx", path)
    os.utime(path, (1, 1))
    after = call("outline", path=str(path))[0]
    assert before != after == call("outline", path=str(FIXTURES / "nested_lists.docx"))[0].replace("nested_lists", "file")


@pytest.mark.parametrize("path, reason", [
    ("missing.docx", "no file or folder"), (str(ROOT / "README.md"), "not a Word"),
    (str(FIXTURES / "password.pdf"), "password"), (str(ROOT / "docchunker"), "no Word or PDF files"),
])
def test_errors_reach_the_assistant(path: str, reason: str) -> None:
    text, failed = call("outline", path=path)
    assert failed and reason in text
