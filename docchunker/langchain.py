"""
DocChunker as a LangChain document loader.

    pip install "docchunker[langchain]"

    from docchunker.langchain import DocChunkerLoader

    docs = DocChunkerLoader("contract.docx", chunk_size=1000).load()

``DocChunkerLoader`` reads files. ``DocChunkerParser`` reads LangChain blobs, for
uploads and for loaders that fetch files from somewhere else.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path

try:
    from langchain_core.document_loaders import BaseBlobParser, BaseLoader
    from langchain_core.documents import Document
    from langchain_core.documents.base import Blob
except ImportError as error:
    raise ImportError('This needs langchain-core: pip install "docchunker[langchain]"') from error

from docchunker.chunker import DocChunker
from docchunker.models.chunk import Chunk
from docchunker.utils.text_utils import get_file_extension

__all__ = ["DocChunkerLoader", "DocChunkerParser"]

# Not left to ``mimetypes``: without a system table it does not know Word files.
_FORMATS = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.template": "dotx",
    "application/vnd.ms-word.document.macroenabled.12": "docm",
    "application/vnd.ms-word.template.macroenabled.12": "dotm",
}


def _document(chunk: Chunk, metadata: dict[str, object]) -> Document:
    merged = {**metadata, **chunk.metadata}
    if not merged["headings"]:  # Chroma refuses an empty list
        del merged["headings"]
    return Document(page_content=chunk.text, metadata=merged)


class DocChunkerLoader(BaseLoader):
    """Loads Word and PDF files as LangChain documents, one for each chunk.

    The documents are already cut to ``chunk_size``. A text splitter after this
    would cut tables and lists again and lose the repeated column names.

    Args:
        file_path: One file, or several.
        chunk_size: Most characters in a document, headings included.
        num_overlapping_elements: List items or table rows repeated from the
            previous chunk.
        min_chunk_size: Shorter paragraphs join their neighbour under the same
            heading. A quarter of ``chunk_size`` if not given.
    """

    def __init__(self, file_path: str | Path | Iterable[str | Path], *, chunk_size: int = 1000,
                 num_overlapping_elements: int = 0, min_chunk_size: int | None = None):
        self.file_paths = [file_path] if isinstance(file_path, (str, Path)) else list(file_path)
        self._chunker = DocChunker(chunk_size=chunk_size, num_overlapping_elements=num_overlapping_elements,
                                   min_chunk_size=min_chunk_size)

    def lazy_load(self) -> Iterator[Document]:
        for path in self.file_paths:
            for chunk in self._chunker.process_document(path):
                yield _document(chunk, {"source": str(path)})


class DocChunkerParser(BaseBlobParser):
    """Reads a LangChain ``Blob`` holding a Word or PDF file.

    The metadata of the blob is kept on every document. The options are the
    same as for ``DocChunkerLoader``.
    """

    def __init__(self, *, chunk_size: int = 1000, num_overlapping_elements: int = 0,
                 min_chunk_size: int | None = None):
        self._chunker = DocChunker(chunk_size=chunk_size, num_overlapping_elements=num_overlapping_elements,
                                   min_chunk_size=min_chunk_size)

    def lazy_parse(self, blob: Blob) -> Iterator[Document]:
        source = blob.source
        metadata = {**blob.metadata, **({"source": source} if source else {})}
        chunks = self._chunker.process_document_bytes(
            blob.as_bytes(), self._format(blob), document_id=source or blob.id or "<blob>")
        for chunk in chunks:
            yield _document(chunk, metadata)

    @staticmethod
    def _format(blob: Blob) -> str:
        mimetype = (blob.mimetype or "").split(";")[0].strip().lower()
        file_format = _FORMATS.get(mimetype) or get_file_extension(blob.source or "")
        if not file_format:
            raise ValueError("Cannot tell the format of this blob: give it a mime_type or a path ending in .docx or .pdf")
        return file_format
