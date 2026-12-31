"""Chunks Word and PDF files with one tool, the way its documentation suggests.

    python benchmarks/tools.py docchunker out.json file1.docx file2.docx
    python benchmarks/tools.py docling out.json --list files.txt
    CHUNK_SIZE=2000 python benchmarks/tools.py langchain out.json --list files.txt

Each tool needs its own environment, because their dependencies conflict:

    docchunker     pip install docchunker
    docling        pip install docling
    unstructured   pip install "unstructured[docx,pdf]"
    markitdown     pip install "markitdown[docx,pdf]" langchain-text-splitters
    langchain      pip install langchain-community langchain-text-splitters docx2txt pypdf
    chonkie        pip install chonkie docx2txt pypdf

langchain_overlap is langchain with a fifth of each chunk repeated in the next.
Chonkie splits text and does not open files, so it gets the same plain text as
LangChain: docx2txt for Word, pypdf for PDF.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import warnings
from collections.abc import Callable
from pathlib import Path

SIZE = int(os.environ.get("CHUNK_SIZE", "1000"))  # characters in a chunk, the same for all


def docchunker() -> Callable[[str], list[str]]:
    from docchunker import DocChunker

    chunker = DocChunker(chunk_size=SIZE)
    return lambda path: [chunk.text for chunk in chunker.process_document(path)]


def docling() -> Callable[[str], list[str]]:
    from docling.chunking import HybridChunker
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer

    class Characters(BaseTokenizer):
        def count_tokens(self, text: str) -> int:
            return len(text)

        def get_max_tokens(self) -> int:
            return SIZE

        def get_tokenizer(self) -> Callable[[str], int]:
            return self.count_tokens

    # Without OCR: none of the benchmarks has scans, and it costs much time.
    converter = DocumentConverter(
        allowed_formats=[InputFormat.DOCX, InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=PdfPipelineOptions(do_ocr=False))})
    chunker = HybridChunker(tokenizer=Characters())

    def run(path: str) -> list[str]:
        document = converter.convert(path).document
        return [chunker.contextualize(chunk=chunk) for chunk in chunker.chunk(dl_doc=document)]

    return run


def unstructured() -> Callable[[str], list[str]]:
    from unstructured.chunking.title import chunk_by_title

    def run(path: str) -> list[str]:
        if path.endswith(".pdf"):
            from unstructured.partition.pdf import partition_pdf
            elements = partition_pdf(filename=path)
        else:
            from unstructured.partition.docx import partition_docx
            elements = partition_docx(filename=path)
        return [chunk.text for chunk in chunk_by_title(elements, max_characters=SIZE)]

    return run


def markitdown() -> Callable[[str], list[str]]:
    from langchain_text_splitters import MarkdownTextSplitter
    from markitdown import MarkItDown

    converter = MarkItDown()
    splitter = MarkdownTextSplitter(chunk_size=SIZE, chunk_overlap=0)
    return lambda path: splitter.split_text(converter.convert(path).text_content)


def langchain(overlap: int = 0) -> Callable[[str], list[str]]:
    from langchain_community.document_loaders import Docx2txtLoader, PyPDFLoader
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(chunk_size=SIZE, chunk_overlap=overlap)

    def run(path: str) -> list[str]:
        loader = PyPDFLoader(path) if path.endswith(".pdf") else Docx2txtLoader(path)
        return [d.page_content for d in splitter.split_documents(loader.load())]

    return run


def langchain_overlap() -> Callable[[str], list[str]]:
    return langchain(SIZE // 5)


def chonkie() -> Callable[[str], list[str]]:
    import docx2txt
    from chonkie import RecursiveChunker
    from pypdf import PdfReader

    chunker = RecursiveChunker(tokenizer="character", chunk_size=SIZE)

    def run(path: str) -> list[str]:
        if path.endswith(".pdf"):
            text = "\n".join(page.extract_text() for page in PdfReader(path).pages)
        else:
            text = docx2txt.process(path)
        return [chunk.text for chunk in chunker.chunk(text)]

    return run


TOOLS = {tool.__name__: tool for tool in (docchunker, docling, unstructured, markitdown, langchain, langchain_overlap,
                                       chonkie)}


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
