"""How many cells of a long table can still be read once the table is cut.

A chunk that says "85.00" answers nothing. A cell counts as readable when one
chunk holds its value, the name of its column and the first cell of its row.

The tables come from WikiTableQuestions (Pasupat and Liang, 2015, CC BY-SA 4.0),
which copied them from Wikipedia, so the author of DocChunker chose neither the
tables nor their column names. Each becomes one Word file: a heading, a line of
text and the table, with nothing merged and the first row marked as header. LibreOffice (``soffice``) turns some
of them into PDF. Needs python-docx.

    git clone --depth 1 https://github.com/ppasupat/WikiTableQuestions wiki
    python benchmarks/tables.py build wiki work
    python benchmarks/tools.py docchunker work/docchunker-docx.json --list work/docx.txt
    python benchmarks/tools.py docchunker work/docchunker-pdf.json --list work/pdf.txt
    python benchmarks/tables.py score work docx docchunker docling ...
"""

from __future__ import annotations

import csv
import json
import random
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

WORD_FILES, PDF_FILES = 200, 50
SHORTEST, LONGEST = 2_000, 20_000  # characters: longer than one chunk, still ordinary


def read(path: Path) -> list[list[str]] | None:
    """The table, or nothing when a right answer would be open to discussion."""
    with path.open(encoding="utf-8", newline="") as file:
        rows = [[re.sub(r"\s+", " ", cell).strip() for cell in row]
                for row in csv.reader(file, escapechar="\\", doublequote=False)]
    if len(rows) < 8 or not 3 <= len(rows[0]) <= 8 or any(len(row) != len(rows[0]) for row in rows):
        return None
    names, keys = rows[0], [row[0] for row in rows[1:]]
    if not all(names) or len(set(names)) < len(names) or not all(keys) or len(set(keys)) < len(keys):
        return None
    if not SHORTEST <= sum(len(cell) for row in rows for cell in row) <= LONGEST:
        return None
    if any(len(cell) > 200 for row in rows for cell in row):
        return None
    return rows


def build(wiki: Path, work: Path) -> None:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.oxml import OxmlElement
    from docx.shared import Cm, Pt

    usable = {}
    for path in sorted((wiki / "csv").rglob("*.csv")):
        rows = read(path)
        if rows is not None:
            usable[f"{path.parent.name}-{path.stem}"] = rows
    chosen = random.Random(2026).sample(sorted(usable), min(WORD_FILES, len(usable)))
    folder = work / "files"
    folder.mkdir(parents=True, exist_ok=True)
    for name in chosen:
        rows = usable[name]
        document = Document()
        # Landscape and small letters, so that the PDF does not break words
        # inside narrow columns, which no tool could be blamed for.
        page = document.sections[0]
        page.orientation, page.page_width, page.page_height = WD_ORIENT.LANDSCAPE, Cm(29.7), Cm(21)
        page.left_margin = page.right_margin = Cm(1.5)
        document.styles["Normal"].font.size = Pt(8)
        document.add_heading("Records", 1)
        document.add_paragraph("The table below lists the records.")
        table = document.add_table(len(rows), len(rows[0]))
        table.style = "Table Grid"
        for cells, row in zip(table.rows, rows):
            for cell, value in zip(cells.cells, row):
                cell.text = value
        # "Repeat header rows" in Word, which tells a tool where the names are.
        table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        document.save(folder / f"{name}.docx")
    word = [str(folder / f"{name}.docx") for name in chosen]
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(folder), *word[:PDF_FILES]],
                   check=True, capture_output=True)
    (work / "docx.txt").write_text("\n".join(word), encoding="utf-8")
    (work / "pdf.txt").write_text("\n".join(path.replace(".docx", ".pdf") for path in word[:PDF_FILES]), encoding="utf-8")
    (work / "tables.json").write_text(json.dumps({name: usable[name] for name in chosen}), encoding="utf-8")
    print(f"{len(usable)} usable tables, {len(word)} Word files, {PDF_FILES} PDF files")


def plain(text: str) -> str:
    """Letters and digits only: Markdown signs and line breaks inside a cell
    are not held against a tool."""
    return f" {' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', text).casefold()))} "


def score(work: Path, kind: str, tools: list[str]) -> None:
    tables = json.loads((work / "tables.json").read_text(encoding="utf-8"))
    paths = [Path(line) for line in (work / f"{kind}.txt").read_text(encoding="utf-8").splitlines()]
    print(f"{'':16}{'cells':>8}{'value kept':>12}{'readable':>10}{'tables with every cell readable':>34}")
    for tool in tools:
        results = json.loads((work / f"{tool}-{kind}.json").read_text(encoding="utf-8"))
        cells = kept = readable = whole = 0
        for path in paths:
            chunks = [plain(chunk) for chunk in results.get(str(path), {}).get("chunks", [])]
            names, *rows = tables[path.stem]
            missed = 0
            for row in rows:
                key = plain(row[0])
                near = [chunk for chunk in chunks if key in chunk]
                for name, value in zip(names[1:], row[1:]):
                    value, name = plain(value), plain(name)
                    if not value.strip() or not name.strip() or not key.strip():
                        continue
                    cells += 1
                    kept += any(value in chunk for chunk in chunks)
                    found = any(value in chunk and name in chunk for chunk in near)
                    readable += found
                    missed += not found
            whole += not missed
        print(f"{tool:16}{cells:8}{100 * kept / cells:11.1f}%{100 * readable / cells:9.1f}%{whole:27} of {len(paths)}")


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        score(Path(sys.argv[2]), sys.argv[3], sys.argv[4:])
