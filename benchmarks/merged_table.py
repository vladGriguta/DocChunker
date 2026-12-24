"""A price list whose first column is merged: can a price still be read after
the table is cut?

    pip install docchunker langchain-community langchain-text-splitters docx2txt python-docx
    python benchmarks/merged_table.py

Four regions, eight plans each. The region is written once, in a cell merged
over its eight rows. A price counts when the chunk that holds it also names its
region and both price columns.
"""

import tempfile
from pathlib import Path

from docx import Document
from langchain_community.document_loaders import Docx2txtLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

from docchunker import DocChunker

REGIONS = ["Europe", "Japan", "Brazil", "Canada"]
PLANS = ["Free trial", "Starter", "Team", "Business", "Business Plus", "Enterprise", "Education", "Nonprofit"]
NAMES = ["Region", "Plan", "Monthly", "Annual"]


def build(path: str) -> None:
    document = Document()
    document.add_heading("Price list 2026", 1)
    document.add_paragraph("Monthly price per seat in USD.")
    table = document.add_table(rows=1, cols=4)
    for cell, name in zip(table.rows[0].cells, NAMES):
        cell.text = name
    price = 101
    for region in REGIONS:
        rows = [table.add_row().cells for _ in PLANS]
        for row, plan in zip(rows, PLANS):
            row[1].text, row[2].text, row[3].text = plan, str(price), str(price + 500)
            price += 1
        rows[0][0].merge(rows[-1][0]).text = region
    document.save(path)


def readable(chunks: list[str]) -> int:
    found = 0
    for i in range(len(REGIONS) * len(PLANS)):
        needed = (str(101 + i), REGIONS[i // len(PLANS)], "Monthly", "Annual")
        found += any(all(word in chunk for word in needed) for chunk in chunks)
    return found


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "prices.docx")
        build(path)
        text = Docx2txtLoader(path).load()[0].page_content
        print("chunk size   LangChain   DocChunker   (of 32 prices)")
        for size in (200, 300, 400, 600, 800, 1000):
            split = RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=0).split_text(text)
            chunks = [chunk.text for chunk in DocChunker(chunk_size=size).process_document(path)]
            print(f"{size:10}{readable(split):12}{readable(chunks):13}")


if __name__ == "__main__":
    main()
