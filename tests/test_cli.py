"""The command line, and the version numbers that have to agree at a release."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from docchunker import DocChunker
from docchunker.cli import main

ROOT = Path(__file__).parent.parent
WORD = ROOT / "data" / "samples" / "complex_document.docx"
FIXTURES = ROOT / "data" / "unittests"


def test_prints_the_chunks(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(WORD), "--chunk-size", "400"]) == 0
    printed = capsys.readouterr().out
    chunks = DocChunker(chunk_size=400).process_document(WORD)
    assert f"===== {len(chunks)} of {len(chunks)} =====" in printed
    assert all(chunk.text in printed for chunk in chunks)


def test_json_has_the_metadata(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(FIXTURES / "nested_lists.pdf"), "--json"]) == 0
    chunks = DocChunker().process_document(FIXTURES / "nested_lists.pdf")
    assert json.loads(capsys.readouterr().out) == [{"text": c.text, "metadata": c.metadata} for c in chunks]


def test_a_file_that_cannot_be_read_is_an_error_without_a_traceback() -> None:
    for name, reason in (("missing.docx", "File not found"), (FIXTURES / "password.pdf", "password")):
        run = subprocess.run([sys.executable, "-m", "docchunker", str(name)], capture_output=True, text=True)
        assert run.returncode == 1
        assert reason in run.stderr and "Traceback" not in run.stderr


def test_a_scanned_page_is_reported_apart_from_the_chunks() -> None:
    run = subprocess.run([sys.executable, "-m", "docchunker", str(FIXTURES / "layout_scanned_page.pdf"), "--json"],
                         capture_output=True, text=True, check=True)
    assert "scanned" in run.stderr
    assert len(json.loads(run.stdout)) == 1


def test_pending_tracked_changes_are_named(tmp_path: Path) -> None:
    docx = pytest.importorskip("docx")
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    document = docx.Document()
    paragraph = document.add_paragraph("The Customer pays within ")
    who = f'{nsdecls("w")} w:id="1" w:author="Lawyer"'
    paragraph._p.append(parse_xml(f"<w:del {who}><w:r><w:delText>30</w:delText></w:r></w:del>"))
    paragraph._p.append(parse_xml(f"<w:ins {who}><w:r><w:t>45</w:t></w:r></w:ins>"))
    paragraph.add_run(" days.")
    document.save(str(tmp_path / "contract.docx"))

    run = subprocess.run([sys.executable, "-m", "docchunker", str(tmp_path / "contract.docx")],
                         capture_output=True, text=True, check=True)
    assert "within 45 days." in run.stdout
    assert 'removed "30", added "45"' in run.stderr


def test_server_json_matches_the_package() -> None:
    """The MCP registry refuses a version or a name that PyPI does not show."""
    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    version = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    assert version is not None
    assert {server["version"], server["packages"][0]["version"]} == {version.group(1)}
    assert f"<!-- mcp-name: {server['name']} -->" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert len(server["description"]) <= 100
