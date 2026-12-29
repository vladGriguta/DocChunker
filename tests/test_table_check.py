"""The table checker people run on the chunks of their own tool."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from docx import Document

SCRIPT = Path(__file__).parent.parent / "benchmarks" / "table_check.py"
spec = importlib.util.spec_from_file_location("table_check", SCRIPT)
assert spec and spec.loader
table_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(table_check)

ROWS = [["City", "2011", "2001"], ["Gaya", "463,454", "385,432"], ["Akola", "427,146", ""]]


@pytest.fixture
def report(tmp_path):
    document = Document()
    table = document.add_table(len(ROWS), 3)
    for cells, row in zip(table.rows, ROWS):
        for cell, value in zip(cells.cells, row):
            cell.text = value
    document.save(tmp_path / "report.docx")
    return tmp_path / "report.docx"


def run(monkeypatch, capsys, report, chunks):
    path = report.parent / "chunks.json"
    path.write_text(json.dumps(chunks), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["table_check.py", str(report), str(path)])
    table_check.main()
    return capsys.readouterr().out


def test_values_without_their_column_name_are_not_readable(monkeypatch, capsys, report):
    out = run(monkeypatch, capsys, report, ["City 2011 2001 Gaya 463,454 385,432", "Akola 427,146"])
    assert "2 of 3 cells readable (67%), 3 values present" in out
    assert '"427,146" is never in one chunk with "2011" and "Akola"' in out


def test_rows_that_carry_their_column_names_are_readable(monkeypatch, capsys, report):
    out = run(monkeypatch, capsys, report, ["City: Gaya | 2011: 463,454 | 2001: 385,432", "City: Akola | 2011: 427,146"])
    assert "3 of 3 cells readable (100%)" in out


def test_chunks_in_another_shape_are_refused(monkeypatch, capsys, report):
    with pytest.raises(SystemExit, match="list of strings"):
        run(monkeypatch, capsys, report, [{"text": "x"}])
