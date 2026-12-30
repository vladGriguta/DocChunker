"""
DocChunker as a parsing engine and chunker for LightRAG.

    pip install docchunker    # next to LightRAG, which finds it by itself

    LIGHTRAG_PARSER=docx:docchunker,pdf:docchunker
    CUSTOM_CHUNKER=docchunker

The engine reads the file and the chunker keeps its cuts. With the engine alone,
LightRAG's own chunker cuts the text again. ``DOCCHUNKER_CHUNK_SIZE`` sets the
most characters in a chunk, headings included. The default of 2,400 stays under
LightRAG's 1,200 tokens even in a table full of numbers.
"""

from __future__ import annotations

import asyncio
import os
import time
from importlib.metadata import version
from typing import Any

from lightrag.chunker import chunking_by_token_size
from lightrag.chunker.registry import ChunkerSpec, register_chunker
from lightrag.constants import FULL_DOCS_FORMAT_RAW
from lightrag.parser.base import BaseParser, ParseContext, ParseResult
from lightrag.parser.registry import ParserSpec, register_parser

NAME = "docchunker"
# LightRAG stores a document as one text, so the cuts have to be visible in it.
SEPARATOR = "\n\n<!-- chunk -->\n\n"


def register_engine() -> None:
    register_parser(ParserSpec(engine_name=NAME, impl="docchunker.lightrag:DocChunkerEngine",
                               suffixes=frozenset({"docx", "docm", "dotx", "dotm", "pdf"})))


def register_chunks() -> None:
    register_chunker(ChunkerSpec(name=NAME, impl="docchunker.lightrag:chunk", version=version("docchunker"),
                                 description="Keeps the chunks of the docchunker engine",
                                 executor_safe=True, accepts_context=True))


class DocChunkerEngine(BaseParser):
    """Reads Word and PDF files on this machine, without a model or a service. No OCR."""

    engine_name = NAME

    async def parse(self, ctx: ParseContext) -> ParseResult:
        from docchunker.chunker import DocChunker

        source = ctx.resolve(self.engine_name).source_path
        chunker = DocChunker(chunk_size=int(os.getenv("DOCCHUNKER_CHUNK_SIZE", "2400")))
        chunks = await asyncio.to_thread(chunker.process_document, source)
        text = SEPARATOR.join(chunk.text for chunk in chunks)
        if not text.strip():
            raise ValueError(f"docchunker found no text in {ctx.file_path}; a scan needs OCR first")

        await ctx.rag._persist_parsed_full_docs(ctx.doc_id, {
            "content": text,
            "file_path": ctx.file_path,
            "parse_format": FULL_DOCS_FORMAT_RAW,
            "parse_engine": self.engine_name,
            "update_time": int(time.time()),
        })
        await ctx.archive_source(str(source))
        return ParseResult(doc_id=ctx.doc_id, file_path=ctx.file_path, parse_format=FULL_DOCS_FORMAT_RAW,
                           content=text, blocks_path="", parse_engine=self.engine_name)


def chunk(tokenizer: Any, content: str, split_by_character: str | None, split_by_character_only: bool,
          chunk_overlap_token_size: int, chunk_token_size: int, *, context: Any) -> list[dict[str, Any]]:
    """One chunk for each chunk of the engine. Other documents are cut by size, as LightRAG does by default."""
    if (context.parse_engine or "").split("(")[0] == NAME:
        split_by_character, split_by_character_only = SEPARATOR, False
    return chunking_by_token_size(tokenizer, content, split_by_character, split_by_character_only,
                                  chunk_overlap_token_size, chunk_token_size)
