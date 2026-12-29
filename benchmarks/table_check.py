"""Can the tables in your Word file still be read after chunking?

A chunk that says "85.00" answers nothing. For every table in the file, this
counts the cells that stand in one chunk together with the name of their column
and the first cell of their row.

    pip install python-docx
    python table_check.py report.docx chunks.json

chunks.json is a list of strings, the chunks your own pipeline makes of that
file: json.dump(chunks, open("chunks.json", "w")). Without it, the file is cut
the usual way (plain text, 1,000 characters), for a first impression:

    pip install python-docx docx2txt langchain-text-splitters
    python table_check.py report.docx

Everything runs on your computer. The first row of a table is taken as its
column names and the first column as the row names, so tables laid out in
another way score lower than they should. Matching is by whole words, and a
short value such as "3" can be found by chance, so treat the result as an upper
estimate. Tables inside other tables are not counted.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    words = re.findall(r"[^\W_]+", text)
    return " " + " ".join(words) + " "


def tables(path: str) -> list[list[list[str]]]:
    from docx import Document

    return [[[cell.text for cell in row.cells] for row in table.rows] for table in Document(path).tables]


def usual_chunks(path: str, size: int = 1000, overlap: int = 0) -> list[str]:
    import docx2txt
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    return RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap).split_text(docx2txt.process(path))


def check(rows: list[list[str]], chunks: list[str]) -> tuple[int, int, int, tuple[str, str, str] | None]:
    """Cells, cells whose value is in some chunk, readable cells, first unreadable one."""
    cells = kept = readable = 0
    lost = None
    names = rows[0]
    for row in rows[1:]:
        with_row = [chunk for chunk in chunks if plain(row[0]) in chunk]
        for name, value in list(zip(names, row))[1:]:
            if not plain(value).strip() or not plain(name).strip() or not plain(row[0]).strip():
                continue
            cells += 1
            kept += any(plain(value) in chunk for chunk in chunks)
            if any(plain(value) in chunk and plain(name) in chunk for chunk in with_row):
                readable += 1
            elif lost is None:
                lost = (row[0], name, value)
    return cells, kept, readable, lost


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    path = sys.argv[1]
    if len(sys.argv) == 3:
        chunks = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        if not isinstance(chunks, list) or not all(isinstance(chunk, str) for chunk in chunks):
            sys.exit("chunks.json must be a list of strings, one for each chunk.")
    else:
        chunks = usual_chunks(path)
    normal = [plain(chunk) for chunk in chunks]
    total = total_readable = 0
    for number, rows in enumerate(tables(path), 1):
        if len(rows) < 2 or len(rows[0]) < 2:
            continue
        cells, kept, readable, lost = check(rows, normal)
        if not cells:
            continue
        total += cells
        total_readable += readable
        print(f"Table {number}: {readable} of {cells} cells readable ({readable / cells:.0%}), {kept} values present")
        if lost:
            print(f'  e.g. "{lost[2]}" is never in one chunk with "{lost[1]}" and "{lost[0]}"')
    if not total:
        sys.exit("No table with a header row and values was found in this file.")
    print(f"\n{total_readable} of {total} cells readable ({total_readable / total:.0%}) in {len(chunks)} chunks")


if __name__ == "__main__":
    main()
