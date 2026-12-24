"""What missing diacritics cost a search in Romanian, and what fixes it.

    pip install "docchunker[stemming]"
    python benchmarks/romanian_search.py

Uses XQuAD-ro (Google DeepMind, CC BY-SA 4.0): 1,190 questions about 240
paragraphs, written and checked by translators. Downloaded on the first run.
"""

from __future__ import annotations

import json
import re
import unicodedata
import urllib.request
from pathlib import Path

from docchunker import Bm25Retriever, Chunk, stemming_tokenizer
from docchunker.evaluation import tokenize

SOURCE = "https://raw.githubusercontent.com/google-deepmind/xquad/master/xquad.ro.json"


def without_diacritics(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def main(path: str = "xquad.ro.json") -> None:
    if not Path(path).exists():
        urllib.request.urlretrieve(SOURCE, path)
    data = json.loads(Path(path).read_text(encoding="utf-8"))["data"]
    paragraphs = [p for article in data for p in article["paragraphs"]]
    chunks = [Chunk(p["context"], {"id": i}) for i, p in enumerate(paragraphs)]
    questions = [(qa["question"], i) for i, p in enumerate(paragraphs) for qa in p["qas"]]
    print(f"{len(questions)} questions, {len(chunks)} paragraphs. Right paragraph first (in the first three):\n")

    tokenizers = {
        "a to z only (DocChunker 0.4.0)": lambda text: re.findall(r"[a-z0-9]+", text.lower()),
        "words as typed": lambda text: re.findall(r"\w+", text.lower()),
        "without diacritics (default)": tokenize,
        "and with word endings removed": stemming_tokenizer("ro"),
    }
    print(f"{'':34}{'typed properly':>18}{'without diacritics':>22}")
    for name, tokenizer in tokenizers.items():
        search = Bm25Retriever(tokenizer=tokenizer)
        search.index(chunks)
        cells = []
        for change in (str, without_diacritics):
            first = third = 0
            for question, wanted in questions:
                found = [chunk.metadata["id"] for chunk, _ in search.retrieve(change(question), k=3)]
                first += found[:1] == [wanted]
                third += wanted in found
            cells.append(f"{100 * first / len(questions):.1f}% ({100 * third / len(questions):.1f}%)")
        print(f"{name:34}{cells[0]:>18}{cells[1]:>22}")


if __name__ == "__main__":
    main()
