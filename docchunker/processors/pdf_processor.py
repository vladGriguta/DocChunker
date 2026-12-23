"""
Processor for PDF documents.
"""

from __future__ import annotations

from typing import BinaryIO
from docchunker.models.chunk import Chunk
from docchunker.processors.base_processor import BaseProcessor
from docchunker.processors.pdf_parser import PdfParser
from docchunker.processors.document_chunker import DocumentChunker


class PdfProcessor(BaseProcessor):
    """
    Processor for PDF documents.
    
    This class handles the extraction and chunking of content from PDF files,
    with special handling for complex structures like tables and lists.
    """

    def __init__(self, chunk_size: int = 1000, num_overlapping_elements: int = 0, min_chunk_size: int | None = None):
        super().__init__(chunk_size=chunk_size, num_overlapping_elements=num_overlapping_elements, min_chunk_size=min_chunk_size)
        self.parser = PdfParser()
        # Reuse the DocumentChunker since it works on the hierarchical structure
        self.chunker = DocumentChunker(chunk_size, num_overlapping_elements=num_overlapping_elements, min_chunk_size=min_chunk_size)

    def process(self, file_input: str | BinaryIO) -> list[Chunk]:
        """Process PDF file and return chunks.
        
        Args:
            file_input: Either a file path (str) or a file-like object (BinaryIO)
        """
        # Step 1: Parse to tagged elements
        elements = self.parser.apply(file_input)

        # Step 2: Convert to chunks
        # For file-like objects, use a generic identifier for chunker
        source_identifier = file_input if isinstance(file_input, str) else "<BytesIO>"
        chunks = self.chunker.apply(elements, source_identifier, source_format="pdf")

        return chunks
