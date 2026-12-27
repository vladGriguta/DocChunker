"""The LangChain loader and parser."""

import asyncio
import subprocess
import sys
from pathlib import Path

import pytest
from langchain_core.documents.base import Blob
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore

from docchunker import DocChunker
from docchunker.langchain import DocChunkerLoader, DocChunkerParser

SAMPLES = Path(__file__).parent.parent / "data" / "samples"
WORD = SAMPLES / "complex_document.docx"
PDF = SAMPLES / "complex_document.pdf"
WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.mark.parametrize("path", [WORD, PDF])
def test_loader_gives_the_chunks_with_their_source(path: Path) -> None:
    chunks = DocChunker(chunk_size=400).process_document(path)
    docs = DocChunkerLoader(path, chunk_size=400).load()

    assert [doc.page_content for doc in docs] == [chunk.text for chunk in chunks]
    assert all(doc.metadata["source"] == str(path) for doc in docs)
    assert docs[0].metadata["headings"] == chunks[0].metadata["headings"]
    assert docs[0].metadata.get("page") == (1 if path == PDF else None)


def test_loader_passes_every_option_on() -> None:
    options = {"chunk_size": 300, "num_overlapping_elements": 1, "min_chunk_size": 50}
    expected = [chunk.text for chunk in DocChunker(**options).process_document(WORD)]
    assert [doc.page_content for doc in DocChunkerLoader(str(WORD), **options).load()] == expected
    assert [doc.page_content for doc in DocChunkerParser(**options).parse(Blob.from_path(WORD))] == expected


def test_loader_takes_several_files_and_can_run_twice() -> None:
    loader = DocChunkerLoader(SAMPLES.glob("complex_document.*"))
    assert {doc.metadata["source"] for doc in loader.load()} == {str(WORD), str(PDF)}
    assert loader.load() == asyncio.run(loader.aload())


def test_loader_reports_a_missing_file() -> None:
    with pytest.raises(FileNotFoundError):
        DocChunkerLoader("missing.docx").load()


def test_no_empty_headings_in_the_metadata(tmp_path: Path) -> None:
    """Chroma refuses a document whose metadata holds an empty list."""
    docx = pytest.importorskip("docx")
    document = docx.Document()
    document.add_paragraph("The office is closed on Friday, and it opens again on Monday.")
    document.save(str(tmp_path / "note.docx"))

    (doc,) = DocChunkerLoader(tmp_path / "note.docx").load()
    assert "headings" not in doc.metadata


@pytest.mark.parametrize("blob, source", [
    (Blob.from_path(PDF), str(PDF)),
    (Blob.from_data(PDF.read_bytes(), mime_type="application/pdf"), None),
    (Blob.from_data(WORD.read_bytes(), mime_type=WORD_TYPE), None),
    (Blob.from_data(WORD.read_bytes(), path="uploads/contract.docx"), "uploads/contract.docx"),
    # Storage services often say no more than "some bytes".
    (Blob.from_data(WORD.read_bytes(), mime_type="application/octet-stream", path="a.docx"), "a.docx"),
])
def test_parser_finds_the_format(blob: Blob, source: "str | None") -> None:
    docs = DocChunkerParser().parse(blob)
    assert "Complex Document for Chunking Tests" in docs[0].page_content
    assert docs[0].metadata.get("source") == source


def test_parser_keeps_the_metadata_of_the_blob() -> None:
    blob = Blob.from_data(WORD.read_bytes(), mime_type=WORD_TYPE,
                          metadata={"source": "s3://bucket/contract.docx", "customer": 42})
    for doc in DocChunkerParser().parse(blob):
        assert doc.metadata["source"] == doc.metadata["document_id"] == "s3://bucket/contract.docx"
        assert doc.metadata["customer"] == 42


@pytest.mark.parametrize("blob, message", [
    (Blob.from_data(b"..."), "Cannot tell the format"),
    (Blob.from_data(b"...", path="notes.txt"), "Unsupported file format: txt"),
])
def test_parser_refuses_other_formats(blob: Blob, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        DocChunkerParser().parse(blob)


def test_documents_go_into_a_vector_store() -> None:
    docs = DocChunkerLoader(WORD).load()
    store = InMemoryVectorStore.from_documents(docs, DeterministicFakeEmbedding(size=64))
    assert store.similarity_search(docs[2].page_content, k=1)[0].metadata["source"] == str(WORD)


def test_docchunker_works_without_langchain() -> None:
    """Only the loader needs langchain-core, and it says how to install it."""
    code = ("import sys; sys.modules['langchain_core'] = None\n"
            "import docchunker\n"
            "try: import docchunker.langchain\n"
            "except ImportError as error: print(error)")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert 'pip install "docchunker[langchain]"' in result.stdout
