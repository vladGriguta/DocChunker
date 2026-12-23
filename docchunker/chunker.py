from __future__ import annotations

import json
import os
import re
import warnings
from io import BytesIO
from pathlib import Path

from docchunker.models.chunk import Chunk
from docchunker.processors.base_processor import BaseProcessor
from docchunker.processors.docx_processor import DocxProcessor
from docchunker.processors.pdf_processor import PdfProcessor
from docchunker.utils.text_utils import get_file_extension


class DocChunker:
    """
    Main class for chunking documents with complex structures.
    
    This class handles the high-level chunking logic, delegating specific
    format processing to specialized processors.
    
    Args:
        chunk_size (int): Target number of characters per chunk. Default: 1000.
        num_overlapping_elements (int): Number of elements to overlap between chunks. Default: 0.
        min_chunk_size (int | None): Minimum target number of characters per paragraph chunk.
            Consecutive small paragraphs under the same heading context are merged until
            this size is reached (while staying within chunk_size). Defaults to chunk_size // 4.
    """

    def __init__(self, chunk_size: int = 1000, num_overlapping_elements: int = 0, min_chunk_size: int | None = None):
        self.chunk_size = chunk_size
        self.num_overlapping_elements = num_overlapping_elements
        self.min_chunk_size = min_chunk_size

        self.processors: dict[str, BaseProcessor] = {
            "docx": DocxProcessor(chunk_size=chunk_size, num_overlapping_elements=num_overlapping_elements, min_chunk_size=min_chunk_size),
            "pdf": PdfProcessor(chunk_size=chunk_size, num_overlapping_elements=num_overlapping_elements, min_chunk_size=min_chunk_size),
        }

    @staticmethod
    def _known_format(name: str) -> str:
        """Word templates and files with macros are DOCX files inside."""
        return "docx" if name in ("docm", "dotx", "dotm") else name

    def _processor(self, name: str) -> BaseProcessor:
        processor = self.processors.get(self._known_format(name))
        if processor is None:
            raise ValueError(f"Unsupported file format: {name}")
        return processor

    def process_document(self, file_path: str | Path) -> list[Chunk]:
        """Process document from file path and return chunks.
        
        Args:
            file_path: Path to the document file
            
        Returns:
            List of Chunk objects
            
        Raises:
            FileNotFoundError: If the file does not exist
            ValueError: If the format is not supported or the file cannot be
                read, for example because it is password protected
            
        Note:
            For processing documents from in-memory bytes, use process_document_bytes() instead.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")
        if os.path.getsize(file_path) == 0:
            raise ValueError(f"The file is empty: {file_path}")

        return self._processor(get_file_extension(file_path)).process(str(file_path))

    def process_document_bytes(self, document_bytes: bytes, file_format: str = "docx",
                               document_id: str = "<BytesIO>") -> list[Chunk]:
        """Process document from bytes and return chunks.
        
        Args:
            document_bytes: The document content as bytes
            file_format: "docx" or "pdf", with or without a leading dot
            document_id: Stored in the metadata of every chunk. Set it to tell
                documents apart when you index more than one.
            
        Returns:
            List of Chunk objects
            
        Raises:
            ValueError: If the file format is not supported
        """
        processor = self._processor(file_format.lower().lstrip("."))
        if not document_bytes:
            raise ValueError("The document is empty (0 bytes)")
        chunks = processor.process(BytesIO(document_bytes))
        for chunk in chunks:
            chunk.metadata["document_id"] = document_id
        return chunks

    def process_documents(self, dir_path: str | Path, regex_pattern: str = "*") -> list[Chunk]:
        r"""Process every supported document in a folder and its subfolders.

        Args:
            dir_path: Folder to search
            regex_pattern: Which file names to take, as a pattern like
                ``"*.docx"`` or as a regular expression like ``r".*\.docx"``

        Files in other formats are skipped, and so are the hidden ``~$`` files
        Word creates next to an open document. A file that cannot be read is
        reported with a warning and does not stop the others.
        """
        all_chunks = []
        try:
            file_paths = sorted(Path(dir_path).rglob(regex_pattern))
        except (ValueError, NotImplementedError):  # not a valid file pattern
            file_paths = []
        if not file_paths and re.search(r"[\\^$|+()]|\.\*", regex_pattern):
            expression = re.compile(regex_pattern)
            file_paths = [p for p in sorted(Path(dir_path).rglob("*")) if expression.fullmatch(p.name)]
        for file_path in file_paths:
            supported = self._known_format(get_file_extension(file_path)) in self.processors
            if not file_path.is_file() or not supported or file_path.name.startswith("~$"):
                continue
            try:
                all_chunks.extend(self.process_document(file_path))
            except ValueError as error:
                warnings.warn(f"Skipped {file_path}: {error}", UserWarning, stacklevel=2)
        return all_chunks

    def export_chunks_to_json(self, chunks: list[Chunk], output_file: str | Path) -> None:
        """
        Export chunks to a JSON file.
        Args:
            chunks: List of chunks to export
            output_file: Path to the output file
        """
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(
                [{"text": c.text, "metadata": c.metadata} for c in chunks],
                f,
                indent=2,
                ensure_ascii=False,
            )
