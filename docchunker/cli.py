"""
DocChunker on the command line.

    docchunker contract.docx                 print the chunks
    docchunker contract.docx --json          the same with their metadata
    docchunker mcp                           serve AI assistants over MCP
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import warnings
from pathlib import Path

from docchunker import DocChunker, __version__
from docchunker.processors.docx_changes import pending_changes


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docchunker", description="Split Word and PDF files into chunks for RAG.",
        epilog='"docchunker mcp" starts the MCP server for Claude, Cursor, VS Code and other assistants.')
    parser.add_argument("path", help="a .docx or .pdf file, or a folder of them")
    parser.add_argument("--chunk-size", type=int, default=1000, help="most characters in a chunk (default: 1000)")
    parser.add_argument("--min-chunk-size", type=int, help="shorter paragraphs are joined (default: a quarter)")
    parser.add_argument("--overlap", type=int, default=0, help="list items or table rows repeated from the previous chunk")
    parser.add_argument("--json", action="store_true", help="print JSON with the metadata of every chunk")
    parser.add_argument("--version", action="version", version=f"docchunker {__version__}")
    return parser


def _serve() -> int:
    try:
        from docchunker.mcp_server import server
    except ImportError as error:
        print(f"docchunker: {error}", file=sys.stderr)
        return 1
    server.run("stdio")
    return 0


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments == ["mcp"]:
        return _serve()
    options = _parser().parse_args(arguments)
    warnings.showwarning = lambda message, *_, **__: print(f"docchunker: {message}", file=sys.stderr)
    chunker = DocChunker(chunk_size=options.chunk_size, num_overlapping_elements=options.overlap,
                         min_chunk_size=options.min_chunk_size)
    path = Path(options.path)
    try:
        chunks = chunker.process_documents(path) if path.is_dir() else chunker.process_document(path)
        changes = pending_changes(path) if path.is_file() and path.suffix.lower() != ".pdf" else None
    except (OSError, ValueError) as error:
        print(f"docchunker: {error}", file=sys.stderr)
        return 1
    if changes:
        print(f"docchunker: {changes}", file=sys.stderr)
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles are often not UTF-8
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if options.json:
            print(json.dumps([{"text": c.text, "metadata": c.metadata} for c in chunks], indent=2, ensure_ascii=False))
        else:
            for number, chunk in enumerate(chunks, 1):
                page = f", page {chunk.metadata['page']}" if "page" in chunk.metadata else ""
                print(f"===== {number} of {len(chunks)}{page} =====\n{chunk.text}\n")
        sys.stdout.flush()
    except BrokenPipeError:  # "docchunker file.docx | head" has seen enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 0


if __name__ == "__main__":
    sys.exit(main())
