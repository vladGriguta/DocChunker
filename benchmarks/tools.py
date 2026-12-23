"""Chunks Word files with one tool, the way its documentation suggests.

    python benchmarks/tools.py docchunker out.json file1.docx file2.docx
    python benchmarks/tools.py docling out.json --list files.txt

Each tool needs its own environment, because their dependencies conflict:

    docchunker     pip install docchunker
    docling        pip install docling
    unstructured   pip install "unstructured[docx]"
    markitdown     pip install "markitdown[docx]" langchain-text-splitters
    langchain      pip install langchain-community langchain-text-splitters docx2txt
"""

from __future__ import annotations

import json
import logging
import sys
import time
import warnings
from collections.abc import Callable
from pathlib import Path

SIZE = 1000  # characters in a chunk, the same for all


def docchunker() -> Callable[[str], list[str]]:
    from docchunker import DocChunker

    chunker = DocChunker(chunk_size=SIZE)
    return lambda path: [chunk.text for chunk in chunker.process_document(path)]


def docling() -> Callable[[str], list[str]]:
    from docling.chunking import HybridChunker
    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import DocumentConverter
    from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer

    class Characters(BaseTokenizer):
        def count_tokens(self, text: str) -> int:
            return len(text)

        def get_max_tokens(self) -> int:
            return SIZE

        def get_tokenizer(self) -> Callable[[str], int]:
            return self.count_tokens

    converter = DocumentConverter(allowed_formats=[InputFormat.DOCX])
    chunker = HybridChunker(tokenizer=Characters())

    def run(path: str) -> list[str]:
        document = converter.convert(path).document
        return [chunker.contextualize(chunk=chunk) for chunk in chunker.chunk(dl_doc=document)]

    return run


def unstructured() -> Callable[[str], list[str]]:
    from unstructured.chunking.title import chunk_by_title
    from unstructured.partition.docx import partition_docx

    return lambda path: [c.text for c in chunk_by_title(partition_docx(filename=path), max_characters=SIZE)]


def markitdown() -> Callable[[str], list[str]]:
    from langchain_text_splitters import MarkdownTextSplitter
    from markitdown import MarkItDown

    converter = MarkItDown()
    splitter = MarkdownTextSplitter(chunk_size=SIZE, chunk_overlap=0)
    return lambda path: splitter.split_text(converter.convert(path).text_content)


def langchain() -> Callable[[str], list[str]]:
    from langchain_community.document_loaders import Docx2txtLoader
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(chunk_size=SIZE, chunk_overlap=0)
    return lambda path: [d.page_content for d in splitter.split_documents(Docx2txtLoader(path).load())]


TOOLS = {tool.__name__: tool for tool in (docchunker, docling, unstructured, markitdown, langchain)}


def main() -> None:
    name, out, *paths = sys.argv[1:]
    if paths and paths[0] == "--list":
        paths = [line for line in Path(paths[1]).read_text(encoding="utf-8").splitlines() if line]
    warnings.filterwarnings("ignore")
    logging.disable(logging.CRITICAL)
    chunks_of = TOOLS[name]()
    results: dict[str, dict[str, object]] = {}
    start = time.perf_counter()
    for path in paths:
        try:
            results[path] = {"chunks": chunks_of(path)}
        except Exception as error:
            results[path] = {"error": f"{type(error).__name__}: {str(error)[:120]}"}
    Path(out).write_text(json.dumps(results), encoding="utf-8")
    failed = sum("error" in result for result in results.values())
    print(f"{name}: {len(paths)} files in {time.perf_counter() - start:.1f} s, {failed} not opened")


if __name__ == "__main__":
    main()
