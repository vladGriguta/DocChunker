"""Runs DocChunker over public PDFs whose right answers are known, on this machine only.

    python benchmarks/backtest.py fetch               # once, about 250 MB
    python benchmarks/backtest.py run                 # a few minutes, prints the score
    python benchmarks/backtest.py run --save before   # keep the answers under a name
    python benchmarks/backtest.py compare before      # what was won and lost since then
    python benchmarks/backtest.py rules               # what each PDF rule earns, about an hour
    python benchmarks/backtest.py score chunks.json   # chunks of another tool, from tools.py
    python benchmarks/backtest.py list                # the files, for tools.py --list

Nothing is sent anywhere and nothing runs in CI. The documents are kept in
``data/backtest``, which git ignores.

Where the documents and their answers come from:

    invoices  ZUGFeRD corpus (Apache 2.0). The XML inside each PDF says what was billed.
    reports   ICDAR 2013 table competition, corrected in 2023 (CDLA Permissive 2.0).
              Government reports of the EU and the US, tables written down cell by cell.
    mixed     Table tests of olmOCR-bench (ODC-BY 1.0). Pages from all over the web.
    columns   Reading order tests of olmOCR-bench. Pages of text: tables must not
              appear where there are none.

A fact is one value of a table. It counts as

    together  when the value stands in one record with what names its row
    named     when the record also says the name of its column

About a third of the documents are the blind set. Their scores are shown but
never which facts failed, so that no rule is written with them in view.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import shutil
import sys
import tarfile
import unicodedata
import urllib.request
import warnings
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

HOME = Path(__file__).resolve().parent.parent / "data" / "backtest"
SIZE = 1000  # characters in a chunk

HUB = "https://huggingface.co/datasets"
ICDAR = f"{HUB}/bsmock/ICDAR-2013-Table-Competition-Corrected/resolve/bdb9585690d261e568fd86e3db78df5f24fbf3ae/ICDAR-2013-Table-Competition-Corrected.tar.gz"
OLM = f"{HUB}/allenai/olmOCR-bench/resolve/54a96a6fb6a2bd3b297e59869491db4d3625b711/bench_data"
CORPUS = "https://codeload.github.com/ZUGFeRD/corpus/tar.gz/031269e9c4f15dc1ce79da7e4b3f7dd5d294f059"


@dataclass(frozen=True)
class Fact:
    document: str
    source: str
    value: str
    beside: tuple[str, ...] = ()  # texts of the same row
    column: str = ""


# --- the documents ---------------------------------------------------------

def _download(url: str, target: Path) -> None:
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    with urllib.request.urlopen(url, timeout=120) as answer, part.open("wb") as file:
        shutil.copyfileobj(answer, file)
    part.rename(target)


def _unpack(archive: Path, target: Path, wanted: str) -> None:
    """Only the files that match, by their own path below ``target``."""
    if target.exists():
        return
    with tarfile.open(archive) as tar:
        for member in tar:
            path = (target / member.name).resolve()
            if member.isfile() and re.search(wanted, member.name) and target.resolve() in path.parents:
                path.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                if source is not None:
                    path.write_bytes(source.read())


def fetch() -> None:
    _download(ICDAR, HOME / "icdar.tar.gz")
    _unpack(HOME / "icdar.tar.gz", HOME / "reports", r"competition-dataset-..?/[^/]*(\.pdf|-str\.xml)$")
    _download(CORPUS, HOME / "corpus.tar.gz")
    _unpack(HOME / "corpus.tar.gz", HOME / "invoices", r"(?i)ZUGFeRDv\d.*\.pdf$|XML-Rechnung.*\.pdf$")
    pages = set()
    for name in ("table_tests", "multi_column"):
        _download(f"{OLM}/{name}.jsonl", HOME / f"{name}.jsonl")
        pages |= {test["pdf"] for test in _tests(name)}
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda page: _download(f"{OLM}/pdfs/{page}", HOME / "olmocr" / page), sorted(pages)))
    facts = _all_facts()
    (HOME / "facts.json").write_text(json.dumps([vars(fact) for fact in facts]), encoding="utf-8")
    for source, count in Counter(fact.source for fact in facts).items():
        documents = {fact.document for fact in facts if fact.source == source}
        print(f"{source:9} {len(documents):4} documents {count:6} facts")


def _tests(name: str) -> list[dict[str, Any]]:
    with (HOME / f"{name}.jsonl").open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


# --- the right answers -----------------------------------------------------

@lru_cache(maxsize=200_000)
def plain(text: str) -> str:
    """Letters and digits as they compare: no spaces, one kind of dash, no note marks."""
    text = unicodedata.normalize("NFKC", re.sub(r"\[\w{1,2}\]", "", text)).casefold()
    return re.sub(r"\s", "", re.sub("[\u2010-\u2015\u2212]", "-", text)).translate(str.maketrans("’‘“”„", "''\"\"\""))


@lru_cache(maxsize=200_000)
def numbers(text: str) -> set[float]:
    found = set()
    for number in re.findall(r"\d[\d.,\u00a0’']*", re.sub(r"(?<=\d) (?=\d{3}\b)", "", text)):
        number = re.sub("[\u00a0’']", "", number).strip(".,")
        for point, thousands in (".,", ",."):
            try:
                found.add(round(float(number.replace(thousands, "").replace(point, ".")), 2))
            except ValueError:
                pass
    return found


def _invoice_facts() -> Iterator[Fact]:
    seen = set()
    for path in sorted(p for p in (HOME / "invoices").rglob("*") if p.suffix.lower() == ".pdf"):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        for name, *amounts in _billed(path):
            total = amounts.pop()
            yield Fact(_id(path), "invoices", total, (name, *(a for a in amounts if a)))


def _billed(path: Path) -> list[tuple[str, str, str, str]]:
    """Name, quantity, price and total of the lines in the XML that a PDF carries."""
    import pypdfium2
    from lxml import etree

    def first(element: Any, name: str) -> Any:
        return next(element.iter("{*}" + name), None)

    def text(element: Any, name: str) -> str:
        found = first(element, name) if element is not None else None
        return (found.text or "").strip() if found is not None else ""

    try:
        pdf = pypdfium2.PdfDocument(path)
        attachments = [bytes(pdf.get_attachment(i).get_data()) for i in range(pdf.count_attachments())]
    except Exception:
        return []
    for data in attachments:
        try:
            root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
        except etree.XMLSyntaxError:
            continue
        lines = [
            (text(first(line, "SpecifiedTradeProduct"), "Name"), text(line, "BilledQuantity"),
             text(first(line, "NetPriceProductTradePrice"), "ChargeAmount"), text(line, "LineTotalAmount"))
            for line in root.iter("{*}IncludedSupplyChainTradeLineItem")]
        if any(name and total for name, *_, total in lines):
            return [line for line in lines if line[0] and line[3]]
    return []


def _report_facts() -> Iterator[Fact]:
    from lxml import etree

    for path in sorted((HOME / "reports").rglob("*-str.xml")):
        document = path.with_name(path.name.replace("-str.xml", ".pdf"))
        if not document.exists():
            continue
        for table in etree.parse(str(path)).iter("table"):
            for region in table.iter("region"):
                yield from _table_facts(_id(document), region)


def _table_facts(document: str, region: Any) -> Iterator[Fact]:
    cells: dict[tuple[int, int], str] = {}
    first_of: set[tuple[int, int]] = set()
    for cell in region.iter("cell"):
        row, column = int(cell.get("start-row")), int(cell.get("start-col"))
        first_of.add((row, column))
        for r in range(row, int(cell.get("end-row") or row) + 1):
            for c in range(column, int(cell.get("end-col") or column) + 1):
                cells[r, c] = " ".join((cell.findtext("content") or "").split())
    if not cells:
        return
    rows, left = sorted({r for r, _ in cells}), min(c for _, c in cells)

    def has_values(row: int) -> bool:
        texts = [t for (r, c), t in cells.items() if r == row and c != left and t]
        return sum(any(ch.isdigit() for ch in t) and not re.fullmatch(r"(19|20)\d\d", t) for t in texts) * 2 >= len(texts) > 0

    body = next((row for row in rows if has_values(row)), None)
    if body is None:
        return
    for row, column in sorted(first_of):
        value, name = cells[row, column], cells.get((row, left), "")
        if row < body or column == left or not value or not name or len(value) < 2:
            continue
        above = [cells.get((r, column), "") for r in rows if r < body]
        yield Fact(document, "reports", value, (name,), next((t for t in reversed(above) if t), ""))


def _mixed_facts() -> Iterator[Fact]:
    for test in _tests("table_tests"):
        beside = tuple(test[k] for k in ("left", "right", "left_heading") if test.get(k))
        if beside or test.get("top_heading"):
            yield Fact(f"olmocr/{test['pdf']}", "mixed", test["cell"], beside, test.get("top_heading") or "")


def _column_facts() -> Iterator[Fact]:
    for test in _tests("multi_column"):
        if test["type"] == "order":
            yield Fact(f"olmocr/{test['pdf']}", "columns", test["before"], (test["after"],))


def _all_facts() -> list[Fact]:
    """The facts that can be read in the text of the PDF: a scan is not a test of a chunker."""
    import pypdfium2

    texts: dict[str, tuple[str, set[float]]] = {}

    def readable(fact: Fact) -> bool:
        if fact.document not in texts:
            try:
                pages = pypdfium2.PdfDocument(HOME / fact.document)
                text = " ".join(page.get_textpage().get_text_bounded() for page in pages)
            except pypdfium2.PdfiumError:
                text = ""
            texts[fact.document] = plain(text), numbers(text)
        letters, amounts = texts[fact.document]
        if fact.source == "invoices":
            return (numbers(fact.value) <= amounts and all(numbers(b) & amounts for b in fact.beside[1:])
                    and all(plain(word) in letters for word in fact.beside[0].split()))
        # Order is a matter of layout, and long texts are cut by the lines of the page.
        return all(plain(t) in letters for t in (fact.value, *fact.beside, fact.column)) or (
            fact.source == "reports" and plain(fact.value) in letters)

    facts = [*_invoice_facts(), *_report_facts(), *_mixed_facts(), *_column_facts()]
    return [fact for fact in dict.fromkeys(facts) if readable(fact)]


def _id(path: Path) -> str:
    return path.relative_to(HOME).as_posix()


def is_blind(document: str) -> bool:
    # Invoices of one folder come from one program, so they stay on one side.
    group = document.rsplit("/", 1)[0] if document.startswith("invoices") else document
    return hashlib.sha256(group.encode()).digest()[0] % 3 == 0


# --- the score -------------------------------------------------------------

@dataclass
class Record:
    text: str
    cells: list[tuple[str, str]]  # name of the column, value


def records(chunk: str) -> list[Record]:
    """The rows in a chunk, as DocChunker ("a: 1 | b: 2") or Docling ("row, b = 2.") writes them."""
    found = []
    for line in chunk.split("\n"):
        if " | " in line:
            found.append(Record(line, [("", cell) for cell in line.strip("| ").split(" | ")]))
        elif " = " in line:
            rows: dict[str, Record] = {}
            for part in re.split(r"\. (?=[^=]{0,200}, [^=]* = )", line):
                name, _, rest = part.partition(", ")
                column, _, value = rest.partition(" = ")
                record = rows.setdefault(name, Record(name, [("", name)]))
                record.text += f" {rest}"
                record.cells.append((column, value.rstrip(".")))
            found += rows.values()
        elif line.strip():
            found.append(Record(line, []))
    return found


def _outcome(fact: Fact, found: list[Record], everything: str) -> tuple[bool, bool]:
    """Whether the value is together with its row, and under its column name."""
    if fact.source == "columns":
        before, after = everything.find(plain(fact.value)), everything.rfind(plain(fact.beside[0]))
        return -1 < before < after, False
    together = named = False
    for record in found:
        text = plain(record.text)
        if fact.source == "invoices":
            total = numbers(fact.value)
            words = [plain(w) for w in fact.beside[0].split()]
            if not total <= numbers(record.text) or not all(numbers(b) & numbers(record.text) for b in fact.beside[1:]):
                continue
            if sum(w in text for w in words) < 0.8 * len(words):
                continue
            together = True
            named = named or any(
                (column or ":" in cell.strip(": ")) and total <= numbers(cell.rsplit(": ", 1)[-1])
                and len(re.findall(r"\d[\d.,]*", cell.rsplit(": ", 1)[-1])) <= 2 for column, cell in record.cells)
            continue
        value, column = plain(fact.value), plain(fact.column)
        if not all(plain(b) in text for b in fact.beside):
            continue
        if not record.cells:
            together = together or value in text
        for name, cell in record.cells:
            cell = plain(cell)
            together = together or cell.startswith(value + ":")  # it is a column name itself
            if cell == value or cell.endswith(":" + value):
                together = True
                named = named or bool(column) and column in (plain(name) or cell[:-len(value)])
    return together, named


def answers(chunks: dict[str, list[str]]) -> dict[str, tuple[bool, bool]]:
    by_document = defaultdict(list)
    for fact in _facts():
        by_document[fact.document].append(fact)
    results = {}
    for document, facts in by_document.items():
        if document not in chunks:
            continue
        found = [record for chunk in chunks[document] for record in records(chunk)]
        everything = plain(" ".join(chunks[document]))
        for fact in facts:
            results[_key(fact)] = _outcome(fact, found, everything)
    return results


def _facts() -> list[Fact]:
    file = HOME / "facts.json"
    if not file.exists():
        sys.exit("No documents yet. Run: python benchmarks/backtest.py fetch")
    return [Fact(**{**fact, "beside": tuple(fact["beside"])}) for fact in json.loads(file.read_text(encoding="utf-8"))]


def _key(fact: Fact) -> str:
    return json.dumps([fact.document, fact.value, fact.beside, fact.column], ensure_ascii=False)


def _shares(results: dict[str, tuple[bool, bool]]) -> dict[tuple[str, bool], tuple[float, float, int]]:
    """Each document weighs the same, so that one long table does not decide."""
    documents: dict[tuple[str, bool], dict[str, list[tuple[Fact, tuple[bool, bool]]]]] = defaultdict(lambda: defaultdict(list))
    for fact in _facts():
        if _key(fact) in results:
            documents[fact.source, is_blind(fact.document)][fact.document].append((fact, results[_key(fact)]))

    def mean(groups: list[list[bool]]) -> float:
        shares = [sum(group) / len(group) for group in groups if group]
        return sum(shares) / len(shares) if shares else float("nan")

    return {key: (
        mean([[o[0] for f, o in facts if f.beside] for facts in group.values()]),
        mean([[o[1] for f, o in facts if f.column or f.source == "invoices"] for facts in group.values()]),
        len(group)) for key, group in documents.items()}


def report(results: dict[str, tuple[bool, bool]], before: dict[str, tuple[bool, bool]] | None = None) -> None:
    now, then = _shares(results), _shares(before) if before else {}

    def show(key: tuple[str, bool], index: int) -> str:
        value = now[key][index]
        if value != value:
            return " " * 14
        change = f"{100 * (value - then[key][index]):+5.1f}" if key in then else ""
        return f"{100 * value:6.1f}% {change:6}"

    print(f"{'':16}{'documents':>9}  {'together':14}  {'named':14}")
    for key in sorted(now, key=lambda key: (key[1], key[0])):
        print(f"{key[0]:10}{'blind' if key[1] else '':6}{now[key][2]:9}  {show(key, 0)}  {show(key, 1)}")


# --- DocChunker ------------------------------------------------------------

def _chunk(task: tuple[str, str]) -> tuple[str, list[str]]:
    document, without = task
    warnings.filterwarnings("ignore")
    logging.disable(logging.CRITICAL)
    from docchunker import DocChunker

    if without:
        RULES[without]()
    try:
        return document, [chunk.text for chunk in DocChunker(chunk_size=SIZE).process_document(str(HOME / document))]
    except Exception as error:
        print(f"{document}: {type(error).__name__}: {error}", file=sys.stderr)
        return document, []


def chunk_all(documents: list[str], without: str = "") -> dict[str, list[str]]:
    # A new process for each run: a rule that was switched off stays off in it.
    with ProcessPoolExecutor() as pool:
        return dict(pool.map(_chunk, [(document, without) for document in documents], chunksize=4))


def _replace(module: str, name: str, value: Callable[..., Any]) -> Callable[[], None]:
    def switch_off() -> None:
        import importlib

        owner: Any = importlib.import_module(f"docchunker.processors.{module}")
        *path, last = name.split(".")
        for part in path:
            owner = getattr(owner, part)
        if not hasattr(owner, last):
            raise AttributeError(f"{module}.{name} is gone, remove it from RULES")
        setattr(owner, last, value)
    return switch_off


#: PDF rules that can be switched off, to see whether they earn their place.
RULES: dict[str, Callable[[], None]] = {
    "is_running_text": _replace("pdf_parser", "is_running_text", lambda *a: False),
    "label_lists": _replace("pdf_parser", "label_lists", lambda *a: []),
    "missing_sides": _replace("pdf_parser", "missing_sides", lambda *a: []),
    "named_tables": _replace("pdf_parser", "named_tables", lambda *a: []),
    "open_tables": _replace("pdf_parser", "open_tables", lambda *a: []),
    "row_names": _replace("pdf_parser", "row_names", lambda *a: {}),
    "split_cell": _replace("pdf_parser", "split_cell", lambda *a: None),
    "names_above": _replace("pdf_parser", "names_above", lambda *a: ([], [], [])),
    "stacked_records": _replace("pdf_parser", "stacked_records", lambda *a: None),
    "without_stripes": _replace("pdf_parser", "without_stripes", lambda drawn, words: drawn),
    "without_line_numbers": _replace("pdf_parser", "without_line_numbers", lambda words, margins: words),
    "without_fifth_lines": _replace("pdf_parser", "without_fifth_lines", lambda words: words),
    "_are_labels": _replace("pdf_layout", "_are_labels", lambda *a: False),
    "_beside_several_lines": _replace("pdf_layout", "_beside_several_lines", lambda *a: []),
    "_goes_on": _replace("pdf_named_tables", "_goes_on", lambda *a: None),
    "_is_own_column": _replace("pdf_layout", "_is_own_column", lambda *a: False),
    "_only_names": _replace("pdf_named_tables", "_only_names", lambda *a: None),
    "_ruled_rows": _replace("pdf_named_tables", "_ruled_rows", lambda *a: None),
    "_names_above": _replace("pdf_layout", "_names_above", lambda *a: None),
    "_shared_columns": _replace("pdf_layout", "_shared_columns", lambda rows, columns, height: columns),
}


def rules(names: list[str]) -> None:
    documents = sorted({fact.document for fact in _facts() if not is_blind(fact.document)})
    whole = answers(chunk_all(documents))
    for name in names or RULES:
        without = answers(chunk_all(documents, name))
        change = Counter()
        for key, outcome in whole.items():
            change["earned" if sum(outcome) > sum(without[key]) else "cost" if sum(outcome) < sum(without[key]) else ""] += 1
        print(f"{name:32} earned {change['earned']:5}  cost {change['cost']:5}", flush=True)


def compare(before: dict[str, tuple[bool, bool]], now: dict[str, tuple[bool, bool]], limit: int) -> None:
    changes: dict[str, list[str]] = defaultdict(list)
    for fact in _facts():
        old, new = before.get(_key(fact)), now.get(_key(fact))
        if old is None or new is None or sum(old) == sum(new) or is_blind(fact.document):
            continue
        sign = "+" if sum(new) > sum(old) else "-"
        changes[fact.document].append(f"  {sign} {fact.beside[0][:40] if fact.beside else ''} / {fact.column[:30]}: {fact.value[:40]}")
    for document, lines in sorted(changes.items(), key=lambda item: -sum(line[2] == "-" for line in item[1])):
        won, lost = (sum(line[2] == sign for line in lines) for sign in "+-")
        print(f"{document}  won {won}, lost {lost}")
        print("\n".join(sorted(lines, key=lambda line: line[2] != "-")[:limit]))
    report(now, before)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("command", choices=("fetch", "run", "compare", "rules", "score", "list"))
    parser.add_argument("names", nargs="*", help="a saved run, a file of chunks, or rules")
    parser.add_argument("--save", default="last", help="name to keep this run under")
    parser.add_argument("--lines", type=int, default=4, help="facts to show for each document")
    options = parser.parse_args()
    runs = HOME / "runs"
    documents = sorted({fact.document for fact in _facts()}) if options.command != "fetch" else []

    def load(name: str) -> dict[str, tuple[bool, bool]]:
        return answers(json.loads((runs / f"{name}.json").read_text(encoding="utf-8")))

    if options.command == "fetch":
        fetch()
    elif options.command == "run":
        chunks = chunk_all(documents)
        runs.mkdir(exist_ok=True)
        (runs / f"{options.save}.json").write_text(json.dumps(chunks), encoding="utf-8")
        report(answers(chunks))
    elif options.command == "compare":
        compare(load(options.names[0]), load(options.names[1] if len(options.names) > 1 else "last"), options.lines)
    elif options.command == "rules":
        rules(options.names)
    elif options.command == "list":
        print("\n".join(str(HOME / document) for document in documents))
    else:
        for name in options.names:
            chunks = {Path(path).resolve().relative_to(HOME).as_posix(): result.get("chunks", [])
                      for path, result in json.loads(Path(name).read_text(encoding="utf-8")).items()}
            print(name)
            report(answers(chunks))


if __name__ == "__main__":
    main()
