"""Asks real questions of public PDFs and checks which chunks a search brings back.

    python benchmarks/retrieval.py fetch                       # once, about 250 MB
    python benchmarks/retrieval.py list finance > files.txt    # the files, for tools.py --list
    python benchmarks/tools.py langchain langchain.json --list files.txt
    python benchmarks/retrieval.py score finance docchunker.json langchain.json
    python benchmarks/retrieval.py misses finance docchunker.json

Needs ``pip install docchunker pypdfium2``, and ``fastembed`` for ``--search embeddings``.

    finance    TAT-DQA (CC BY 4.0). One or two pages of financial reports.
    contracts  CUAD (CC BY 4.0). Whole contracts, answers marked by lawyers.

An answer counts only when all that it needs stands in one chunk: a sentence
as a whole, or a value with the name of its row and of its column. Two numbers
are measured for each tool:

    whole   the answer is whole in some chunk, wherever that chunk ranks
    found   it is whole in the best chunks that fit in a number of characters

The number of characters is the same for every tool, so larger chunks or
repeated column names have no free advantage. The last chunk is cut where the
limit falls. Each question searches only its own document.

About a third of the documents are the blind set: ``misses`` never shows them.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import random
import re
import sys
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent / "datasets"))

LIMITS = (1000, 2000, 4000)
Outcome = dict[str, bool]


# --- does a chunk hold the answer ------------------------------------------

def letters(text: str) -> str:
    """Letters and digits only: tools differ in quotes, dashes and spaces."""
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


@lru_cache(maxsize=100_000)
def _number(text: str) -> re.Pattern[str] | None:
    """A pattern for a text that is a number, so that 351 is not found in 1,351."""
    core = unicodedata.normalize("NFKC", text).strip(" $€£%()+-\u2010\u2011\u2012\u2013\u2014\u2212*")
    if not re.fullmatch(r"\d[\d.,\s]*", core):
        return None
    digits = r"\s*".join(re.escape(c) for c in re.sub(r"\s", "", core))
    return re.compile(rf"(?<!\d)(?<!\d[.,]){digits}(?![.,]?\d)")


class Text:
    def __init__(self, text: str):
        self.plain, self.letters = unicodedata.normalize("NFKC", text), letters(text)

    def holds(self, wanted: list[str]) -> bool:
        return all(pattern.search(self.plain) is not None if (pattern := _number(text))
                   else letters(text) in self.letters for text in wanted)


def answered(question: dict[str, Any], texts: list[Text]) -> bool:
    if "any_of" in question:
        return any(text.holds(wanted) for wanted in question["any_of"] for text in texts)
    groups = question.get("evidence_groups") or [question["evidence"]]
    return all(any(text.holds(wanted) for text in texts) for wanted in groups)


# --- search ----------------------------------------------------------------

def by_words(chunks: list[str], questions: list[str]) -> list[list[int]]:
    from docchunker.evaluation import Bm25Retriever
    from docchunker.models.chunk import Chunk

    items = [Chunk(text, {}) for text in chunks]
    place = {id(item): i for i, item in enumerate(items)}
    retriever = Bm25Retriever()
    retriever.index(items)
    return [[place[id(item)] for item, _ in retriever.retrieve(q, k=len(items))] for q in questions]


def by_meaning(chunks: list[str], questions: list[str]) -> list[list[int]]:
    # Texts of one length together: a batch takes as long as its longest text.
    order = sorted(range(len(chunks)), key=lambda i: len(chunks[i]))
    vectors = dict(zip(order, _model().embed([chunks[i] for i in order], batch_size=8)))
    return [sorted(range(len(chunks)), key=lambda i: -float(vector @ vectors[i]))
            for vector in _model().query_embed(questions)]


@lru_cache(maxsize=1)
def _model() -> Any:
    from fastembed import TextEmbedding

    return TextEmbedding("BAAI/bge-small-en-v1.5")


SEARCH = {"words": by_words, "embeddings": by_meaning}


def within(limit: int, chunks: list[str], ranking: list[int]) -> list[Text]:
    found = []
    for i in ranking:
        if limit <= 0:
            break
        found.append(Text(chunks[i][:limit]))
        limit -= len(chunks[i])
    return found


# --- the score -------------------------------------------------------------

def is_blind(document: str) -> bool:
    return hashlib.sha256(document.encode()).digest()[0] % 3 == 0


def outcomes(documents: list[dict[str, Any]], results: dict[str, Any], search: str) -> dict[str, dict[str, Outcome]]:
    """For each document and question. A file that was not opened answers nothing."""
    scores: dict[str, dict[str, Outcome]] = {}
    for document in documents:
        chunks = [c for c in results.get(document["path"], {}).get("chunks", []) if c.strip()]
        texts, questions = [Text(c) for c in chunks], document["questions"]
        rankings = SEARCH[search](chunks, [q["question"] for q in questions]) if chunks else [[] for _ in questions]
        scores[document["id"]] = {
            q["id"]: {"whole": answered(q, texts),
                      **{str(limit): answered(q, within(limit, chunks, ranking)) for limit in LIMITS}}
            for q, ranking in zip(questions, rankings)}
    return scores


def _shares(scores: dict[str, dict[str, Outcome]], wanted: set[str], key: str) -> dict[str, float]:
    """The share of each document. Each weighs the same, so that one long file does not decide."""
    shares = {}
    for document, answers in scores.items():
        values = [outcome[key] for question, outcome in answers.items() if question in wanted]
        if values:
            shares[document] = sum(values) / len(values)
    return shares


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def _interval(first: dict[str, float], other: dict[str, float]) -> tuple[float, float]:
    """95% of the differences between two tools when the documents are drawn again."""
    differences, draw = [first[d] - other[d] for d in first], random.Random(0)
    means = sorted(_mean(draw.choices(differences, k=len(differences))) for _ in range(2000))
    return means[50], means[1949]


def report(documents: list[dict[str, Any]], tools: dict[str, dict[str, dict[str, Outcome]]], kinds: bool,
           blind: bool) -> None:
    groups: dict[str, set[str]] = defaultdict(set)
    for document in documents:
        for question in document["questions"]:
            groups["blind" if blind else "all"].add(question["id"])
            if kinds:
                groups[question["kind"]].add(question["id"])
            if is_blind(document["id"]) and not blind:
                groups["blind"].add(question["id"])
    first = next(iter(tools))
    for group, wanted in groups.items():
        print(f"\n{group}: {len(wanted)} questions   (in brackets: {first} minus this tool, 95% interval)")
        print(f"{'':14}" + "".join(f"{key:>22}" for key in ("whole", *(f"found in {limit}" for limit in LIMITS))))
        for name, scores in tools.items():
            line = f"{name:14}"
            for key in ("whole", *map(str, LIMITS)):
                shares = _shares(scores, wanted, key)
                cell = f"{100 * _mean(list(shares.values())):.1f}%"
                if name != first:
                    low, high = _interval(_shares(tools[first], wanted, key), shares)
                    cell += f" ({100 * low:+.0f} to {100 * high:+.0f})"
                line += f"{cell:>22}"
            print(line)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("command", choices=("fetch", "list", "score", "misses"))
    parser.add_argument("dataset", nargs="?", choices=("finance", "contracts"))
    parser.add_argument("files", nargs="*", help="chunks from tools.py, the first one is compared with the others")
    parser.add_argument("--search", choices=tuple(SEARCH), default="words")
    parser.add_argument("--blind", action="store_true", help="only the blind set, as embeddings take long")
    parser.add_argument("--save", help="write every outcome to this file")
    options = parser.parse_args()
    if options.command == "fetch":
        for name in ("finance", "contracts"):
            importlib.import_module(name).fetch()
        return
    if options.dataset is None:
        parser.error("name a dataset")
    documents = importlib.import_module(options.dataset).load()
    if options.blind:
        documents = [document for document in documents if is_blind(document["id"])]
    if options.command == "list":
        print("\n".join(document["path"] for document in documents))
        return
    loaded = {Path(name).stem: json.loads(Path(name).read_text(encoding="utf-8")) for name in options.files}
    if options.command == "misses":
        for results in loaded.values():
            for document in documents:
                texts = [Text(c) for c in results.get(document["path"], {}).get("chunks", [])]
                for question in document["questions"]:
                    if not is_blind(document["id"]) and not answered(question, texts):
                        print(json.dumps({"path": document["path"], **question}, ensure_ascii=False))
        return
    tools = {name: outcomes(documents, results, options.search) for name, results in loaded.items()}
    if options.save:
        Path(options.save).write_text(json.dumps(tools), encoding="utf-8")
    report(documents, tools, options.dataset == "finance", options.blind)


if __name__ == "__main__":
    main()
