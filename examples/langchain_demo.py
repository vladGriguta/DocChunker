"""Search a Word file through LangChain, without an API key.

    pip install docchunker langchain-core

Swap ``DeterministicFakeEmbedding`` for real embeddings (OpenAI, Mistral,
sentence-transformers) and the rest stays the same.
"""

from pathlib import Path

from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore

from docchunker import DocChunker

path = Path(__file__).parent.parent / "data" / "samples" / "complex_document.docx"
documents = [Document(chunk.text, metadata=chunk.metadata) for chunk in DocChunker(chunk_size=1000).process_document(path)]

store = InMemoryVectorStore(DeterministicFakeEmbedding(size=256))
store.add_documents(documents)

# Fake embeddings know nothing about meaning: only the same text finds itself.
best = store.similarity_search(documents[5].page_content, k=1)[0]
print(f"{len(documents)} chunks in the store. Best match, from {best.metadata['headings']}:\n")
print(best.page_content[:400])
