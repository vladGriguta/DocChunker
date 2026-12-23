"""
DocChunker: A specialized document chunking library for complex document structures.

This library provides tools to process and chunk documents with complex structures
including tables and nested lists in DOCX and PDF files.
"""

from importlib.metadata import PackageNotFoundError, version

from docchunker.chunker import DocChunker
from docchunker.evaluation import (
    Bm25Retriever,
    EvalDataset,
    EvalQuery,
    EvalReport,
    KeywordRetriever,
    Retriever,
    RetrievalEvaluator,
    compare_configs,
    stemming_tokenizer,
)
from docchunker.models.chunk import Chunk

try:
    __version__ = version("docchunker")
except PackageNotFoundError:  # running from a copy that is not installed
    __version__ = "unknown"

__all__ = [
    "DocChunker",
    "Chunk",
    "Bm25Retriever",
    "EvalDataset",
    "EvalQuery",
    "EvalReport",
    "KeywordRetriever",
    "Retriever",
    "RetrievalEvaluator",
    "compare_configs",
    "stemming_tokenizer",
]
