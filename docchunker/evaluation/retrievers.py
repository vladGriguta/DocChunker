"""
Lightweight lexical retrievers used to evaluate chunk quality.

Both built-in retrievers are dependency-free. To evaluate with an
embedding-based retriever (sentence-transformers, OpenAI embeddings, a vector
database, ...), implement the ``Retriever`` protocol -- ``index(chunks)`` and
``retrieve(query, k)`` -- and pass your instance to ``RetrievalEvaluator``.
No embedding dependency is required or bundled by DocChunker.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from docchunker.models.chunk import Chunk
from docchunker.utils.text_utils import fold_text

#: Turns a text into the words to search for.
Tokenizer = Callable[[str], list[str]]

# Chinese and Japanese are written without spaces: every character is a token.
_TOKEN_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]|[^\W_\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]+")

_LANGUAGE_CODES = {
    "ar": "arabic", "da": "danish", "de": "german", "el": "greek", "en": "english",
    "es": "spanish", "fi": "finnish", "fr": "french", "hu": "hungarian", "it": "italian",
    "nl": "dutch", "no": "norwegian", "pt": "portuguese", "ro": "romanian",
    "ru": "russian", "sv": "swedish", "tr": "turkish",
}


def tokenize(text: str) -> list[str]:
    """Words in lower case and without diacritics, for any language.

    Without this "condiții" would be cut into "condi" and "ii", and someone who
    types "conditii" would find nothing.
    """
    return _TOKEN_RE.findall(fold_text(text))


def stemming_tokenizer(language: str) -> Tokenizer:
    """A tokenizer that also matches other forms of a word.

    "concediul", "concedii" and "concediului" then count as the same word,
    which matters a lot in languages with many endings.

    Args:
        language: Name or two-letter code, for example ``"romanian"`` or ``"ro"``.

    Raises:
        ImportError: If the optional dependency is missing. Install it with
            ``pip install "docchunker[stemming]"``.
        ValueError: If there is no stemmer for the language.
    """
    try:
        import snowballstemmer
    except ImportError as error:
        raise ImportError(
            'Stemming needs an extra package: pip install "docchunker[stemming]"'
        ) from error
    name = _LANGUAGE_CODES.get(language.lower(), language.lower())
    try:
        stemmer = snowballstemmer.stemmer(name)
    except KeyError as error:
        raise ValueError(f"No stemmer for {language!r}") from error

    def tokenizer(text: str) -> list[str]:
        return [str(stem) for stem in stemmer.stemWords(tokenize(text))]

    return tokenizer


@runtime_checkable
class Retriever(Protocol):
    """Minimal retriever interface for retrieval evaluation.

    Any object with these two methods can be used with
    ``RetrievalEvaluator`` -- e.g. a wrapper around an embedding model or a
    vector store. Scores only need to be internally consistent (higher is
    more relevant); they are never compared across retrievers.
    """

    def index(self, chunks: list[Chunk]) -> None:
        """Build (or rebuild) the index over the given chunks."""
        ...

    def retrieve(self, query: str, k: int = 5) -> list[tuple[Chunk, float]]:
        """Return the top-k chunks with scores, best first."""
        ...


class Bm25Retriever:
    """BM25 (Okapi) ranking over chunk texts. No external dependencies.

    Args:
        k1: Term-frequency saturation parameter. Default: 1.5.
        b: Length-normalization parameter. Default: 0.75.
        tokenizer: How texts are split into words. Default: ``tokenize``. Use
            ``stemming_tokenizer("ro")`` for a language with many word forms.
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75, tokenizer: Tokenizer = tokenize):
        self.k1 = k1
        self.b = b
        self.tokenizer = tokenizer
        self._chunks: list[Chunk] = []
        self._doc_term_counts: list[Counter[str]] = []
        self._doc_lengths: list[int] = []
        self._avg_doc_length: float = 0.0
        self._doc_freq: Counter[str] = Counter()

    def index(self, chunks: list[Chunk]) -> None:
        self._chunks = list(chunks)
        self._doc_term_counts = []
        self._doc_lengths = []
        self._doc_freq = Counter()
        for chunk in self._chunks:
            tokens = self.tokenizer(chunk.text)
            counts = Counter(tokens)
            self._doc_term_counts.append(counts)
            self._doc_lengths.append(len(tokens))
            self._doc_freq.update(counts.keys())
        total = sum(self._doc_lengths)
        self._avg_doc_length = total / len(self._chunks) if self._chunks else 0.0

    def _idf(self, term: str) -> float:
        n = len(self._chunks)
        df = self._doc_freq.get(term, 0)
        return math.log((n - df + 0.5) / (df + 0.5) + 1.0)

    def retrieve(self, query: str, k: int = 5) -> list[tuple[Chunk, float]]:
        query_terms = self.tokenizer(query)
        scored: list[tuple[Chunk, float]] = []
        for chunk, counts, length in zip(
            self._chunks, self._doc_term_counts, self._doc_lengths
        ):
            score = 0.0
            for term in query_terms:
                tf = counts.get(term, 0)
                if tf == 0:
                    continue
                norm = 1.0 - self.b + self.b * (length / self._avg_doc_length)
                score += self._idf(term) * tf * (self.k1 + 1) / (tf + self.k1 * norm)
            if score > 0.0:
                scored.append((chunk, score))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:k]


class KeywordRetriever:
    """Baseline retriever scoring chunks by query-term overlap.

    The score is the fraction of unique query terms present in the chunk.
    Useful as a sanity baseline against BM25.
    """

    def __init__(self, tokenizer: Tokenizer = tokenize) -> None:
        self.tokenizer = tokenizer
        self._chunks: list[Chunk] = []
        self._doc_terms: list[set[str]] = []

    def index(self, chunks: list[Chunk]) -> None:
        self._chunks = list(chunks)
        self._doc_terms = [set(self.tokenizer(chunk.text)) for chunk in self._chunks]

    def retrieve(self, query: str, k: int = 5) -> list[tuple[Chunk, float]]:
        query_terms = set(self.tokenizer(query))
        if not query_terms:
            return []
        scored: list[tuple[Chunk, float]] = []
        for chunk, terms in zip(self._chunks, self._doc_terms):
            overlap = len(query_terms & terms)
            if overlap:
                scored.append((chunk, overlap / len(query_terms)))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:k]
