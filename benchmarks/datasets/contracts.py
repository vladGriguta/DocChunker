"""Commercial contracts with clauses marked by lawyers, as questions with evidence.

    python -I benchmarks/datasets/contracts.py    # downloads about 70 MB, prints the counts

The data is CUAD v1 of The Atticus Project (CC BY 4.0; the contracts themselves are
public filings from EDGAR): 510 contracts as PDF and the passages that experts marked
in them for 41 kinds of clause. It is kept in ``data/backtest/contracts``, which git ignores.

Which contracts: all titles are put in the order of the SHA-256 of the title and the
first 150 are taken. Skipped are scans, also those with a text layer from OCR (more than
half of the pages are one picture or have under 100 characters), titles without a PDF,
contracts without a question, and copies of a contract that was taken already.

Which questions: one fixed question for each kind of clause, written from the
description of the kind. The template questions of CUAD are not used. A question is
kept where experts marked at least one passage that can be used as evidence:

    - names and bare dates (document name, parties, agreement date, effective date) are left out
    - passages over 800 characters do not fit in a chunk of 1,000, and those under
      40 letters are found anywhere: both are left out
    - a passage that ends with a colon only leads in to its answer and is left out
    - a passage that is not in the text of the PDF is left out
    - a passage that goes on over a page break with a page number, header or footer in
      it is split there, and the parts must stand in one chunk

The wording is that of the PDF at the marked place: CUAD writes other quotation marks.

A question with one passage has ``evidence``, a list of strings that must all stand in
one chunk. A question with several has ``any_of``, a list of such lists: one is enough.
Compare without spaces and case, with one kind of quotation mark, and without ANY dash
(also U+00AD, U+FFFE and U+0002): PDF readers differ on a dash at the end of a line.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

HOME = Path(__file__).resolve().parent.parent.parent / "data" / "backtest" / "contracts"
REVISION = "a3c393f5d103fd0c516374e4fdff676c8176dcb1"
HUB = "https://huggingface.co"
FILES = f"{HUB}/api/datasets/theatticusproject/cuad/revision/{REVISION}"
CUAD = f"{HUB}/datasets/theatticusproject/cuad/resolve/{REVISION}"

CONTRACTS = 150
LONGEST = 800  # characters
SHORTEST = 40  # letters, digits and signs, without spaces
EDGE = 4  # lines at the top and bottom of a page where headers and footers stand

LEFT_OUT = {"Document Name", "Parties", "Agreement Date", "Effective Date"}
QUESTIONS = {
    "Expiration Date": "When does the initial term of the contract expire?",
    "Renewal Term": "How is the contract renewed or extended after the initial term, and for how long?",
    "Notice Period To Terminate Renewal": "How much notice must a party give to prevent the contract from renewing?",
    "Governing Law": "Which state's or country's law governs the contract?",
    "Most Favored Nation": "Is the buyer entitled to better terms if a third party is offered them?",
    "Non-Compete": "Is a party restricted from competing with the other party or from operating in a certain territory or business?",
    "Exclusivity": "Is there an exclusive dealing commitment between the parties?",
    "No-Solicit Of Customers": "Is a party forbidden to solicit or contract with the customers or partners of the other party?",
    "Competitive Restriction Exception": "What exceptions are there to the non-compete, exclusivity or customer non-solicitation restrictions?",
    "No-Solicit Of Employees": "Is a party forbidden to solicit or hire the employees or contractors of the other party?",
    "Non-Disparagement": "Is a party required not to disparage the other party?",
    "Termination For Convenience": "Can a party terminate the contract without cause by giving notice?",
    "Rofr/Rofo/Rofn": "Does a party have a right of first refusal, first offer or first negotiation?",
    "Change Of Control": "What happens if a party undergoes a change of control, such as a merger or a sale of its business?",
    "Anti-Assignment": "Is consent or notice required to assign the contract to a third party?",
    "Revenue/Profit Sharing": "Must a party share revenue or profit with the other party?",
    "Price Restrictions": "Is a party restricted in raising or reducing its prices?",
    "Minimum Commitment": "What minimum amount or number of units must a party buy?",
    "Volume Restriction": "What happens if the use of the product or services exceeds a certain volume or threshold?",
    "Ip Ownership Assignment": "Does intellectual property created by one party become the property of the other party?",
    "Joint Ip Ownership": "Is any intellectual property jointly owned by the parties?",
    "License Grant": "What license does one party grant to the other?",
    "Non-Transferable License": "Is the license non-transferable, or is its transfer to a third party limited?",
    "Affiliate License-Licensor": "Is a license granted by affiliates of the licensor, or over their intellectual property?",
    "Affiliate License-Licensee": "Does the license extend to affiliates of the licensee?",
    "Unlimited/All-You-Can-Eat-License": "Does a party have an enterprise license or one for unlimited use?",
    "Irrevocable Or Perpetual License": "Is any license irrevocable or perpetual?",
    "Source Code Escrow": "Must a party deposit its source code in escrow, and when is it released?",
    "Post-Termination Services": "What obligations does a party have after the contract ends or expires?",
    "Audit Rights": "Does a party have the right to audit the books, records or premises of the other party?",
    "Uncapped Liability": "For which breaches is the liability of a party not limited?",
    "Cap On Liability": "What limits are there on the liability of a party, or on the time to bring claims?",
    "Liquidated Damages": "Are liquidated damages or a termination fee due for breach or termination?",
    "Warranty Duration": "How long does the warranty against defects or errors last?",
    "Insurance": "What insurance must a party maintain?",
    "Covenant Not To Sue": "Is a party forbidden to contest the other party's intellectual property or to bring claims against it?",
    "Third Party Beneficiary": "Can anyone who is not a party to the contract enforce its terms as a beneficiary?",
}

PAGE_NUMBER = re.compile(r"(?i)(page)?[\W_]*([a-z]{1,2}[-.])?(\d{1,3}|[ivxl]{1,6})([\W_]*(of|/)?[\W_]*\d{1,3})?[\W_]*")


# --- the documents ---------------------------------------------------------

def _download(url: str, target: Path) -> None:
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=120) as answer, part.open("wb") as file:
                shutil.copyfileobj(answer, file)
            break
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 5:
                raise
            time.sleep(int(error.headers.get("Retry-After") or 60))  # the hub asks to slow down
    part.rename(target)


def _id(title: str) -> str:
    """A safe file name: titles hold dots, commas and spaces."""
    name = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")[:50]
    return f"{name}_{hashlib.sha256(title.encode()).hexdigest()[:8]}"


def fetch() -> None:
    """Downloads what is missing, then writes the questions anew."""
    _download(FILES, HOME / "files.json")
    _download(f"{CUAD}/CUAD_v1/CUAD_v1.json", HOME / "CUAD_v1.json")
    _download(f"{CUAD}/CUAD_v1/master_clauses.csv", HOME / "master_clauses.csv")
    files = [file["rfilename"] for file in json.loads((HOME / "files.json").read_text(encoding="utf-8"))["siblings"]]
    # Three file names have a space or a dash more than the title.
    pdfs = {file.rsplit("/", 1)[1][:-4].rstrip(" -"): file for file in files if file.lower().endswith(".pdf")}
    contracts = json.loads((HOME / "CUAD_v1.json").read_text(encoding="utf-8"))["data"]
    counts: Counter[str] = Counter()
    taken: list[dict[str, Any]] = []
    seen: set[str] = set()
    for contract in sorted(contracts, key=lambda c: hashlib.sha256(c["title"].encode()).hexdigest()):
        if len(taken) == CONTRACTS:
            break
        title = contract["title"]
        file = pdfs.get(title.rstrip(" -"))
        if file is None:
            counts["contracts: no PDF"] += 1
            continue
        path = HOME / "pdf" / f"{_id(title)}.pdf"
        _download(f"{CUAD}/{urllib.parse.quote(file)}", path)
        pages, scanned = _pages(path)
        if not pages or scanned * 2 > len(pages):
            counts["contracts: scan"] += 1
            continue
        own: Counter[str] = Counter()
        questions = _questions(contract, pages, own)
        passages = {_letters(" ".join(e)) for q in questions for e in q.get("any_of", [q.get("evidence")])}
        if len(passages & seen) * 2 > len(passages):
            counts["contracts: copy of another"] += 1
            continue
        if not questions:
            counts["contracts: no question"] += 1
            continue
        seen |= passages
        counts += own
        taken.append({"id": _id(title), "questions": questions})
    counts["contracts"], counts["questions"] = len(taken), sum(len(c["questions"]) for c in taken)
    (HOME / "questions.json").write_text(json.dumps(taken), encoding="utf-8")
    for name, count in sorted(counts.items()):
        print(f"{name:45} {count:6}")


def load() -> list[dict[str, Any]]:
    file = HOME / "questions.json"
    if not file.exists():
        raise SystemExit("No contracts yet. Run: python -I benchmarks/datasets/contracts.py")
    return [{"id": contract["id"], "path": str(HOME / "pdf" / f"{contract['id']}.pdf"), "questions": contract["questions"]}
            for contract in json.loads(file.read_text(encoding="utf-8"))]


def short_answers() -> dict[str, str]:
    """What the lawyers wrote down in a few words, such as "Nevada" or "90 days", by question."""
    def letters(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", re.sub(r"(?i)\.pdf$", "", text).lower())

    with (HOME / "master_clauses.csv").open(encoding="utf-8", newline="") as file:
        rows = {letters(row["Filename"]): {letters(name): value for name, value in row.items()} for row in csv.DictReader(file)}
    contracts = json.loads((HOME / "CUAD_v1.json").read_text(encoding="utf-8"))["data"]
    row_of = {_id(contract["title"]): rows.get(letters(contract["title"]), {}) for contract in contracts}
    return {question["id"]: row_of[contract["id"]].get(letters(question["kind"] + "answer"), "").strip()
            for contract in load() for question in contract["questions"]}


# --- the evidence ----------------------------------------------------------

def _letters(text: str) -> str:
    """Text as it compares: no spaces, case, dashes or invisible signs."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[\s\-\u2010-\u2015\u2212\u00ad\u200b\ufffe\ufeff\x00-\x1f]", "", text)
    return text.translate(str.maketrans("’‘“”„", "''\"\"\""))


def _pages(path: Path) -> tuple[list[str], int]:
    """The text of each page, and how many pages are pictures or nearly empty."""
    import pypdfium2

    texts, scanned = [], 0
    try:
        for page in pypdfium2.PdfDocument(path):
            texts.append(page.get_textpage().get_text_bounded())
            width, height = page.get_size()
            pictures = [item.get_bounds() for item in page.get_objects([pypdfium2.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3)]
            covered = any((right - left) * (top - bottom) > 0.6 * width * height for left, bottom, right, top in pictures)
            scanned += covered or len(texts[-1].strip()) < 100
    except pypdfium2.PdfiumError:
        return [], 0
    return texts, scanned


class _Text:
    """The letters of a PDF, each with its place and whether it is in a header or footer."""

    def __init__(self, pages: list[str]) -> None:
        self.raw = "\n".join(pages)
        self.places: list[int] = []
        self.outside: list[bool] = []
        letters: list[str] = []
        lines = [page.splitlines(keepends=True) for page in pages]
        edges = [self._edge(page) for page in lines]
        often = Counter(name for page, edge in zip(lines, edges) for name in {self._name(page[i]) for i in edge})
        needed = max(2, len(pages) / 5)
        at = 0
        for page, edge in zip(lines, edges):
            for i, line in enumerate(page):
                name = self._name(line)
                outside = i in edge and (bool(PAGE_NUMBER.fullmatch(line.strip())) or bool(name) and often[name] >= needed)
                for place, sign in enumerate(line, at):
                    for letter in _letters(sign):
                        letters.append(letter)
                        self.places.append(place)
                        self.outside.append(outside)
                at += len(line)
            at += 1  # the line break between pages
        self.letters = "".join(letters)
        self.body = "".join(letter for letter, outside in zip(letters, self.outside) if not outside)

    @staticmethod
    def _edge(lines: list[str]) -> set[int]:
        filled = [i for i, line in enumerate(lines) if line.strip()]
        return {*filled[:EDGE], *filled[-EDGE:]}

    @staticmethod
    def _name(line: str) -> str:
        return re.sub(r"\d", "", _letters(line))

    def parts(self, passage: str) -> list[str] | None:
        """The passage as the PDF writes it, without headers and footers. None if it is not there."""
        letters = _letters(passage)
        start = self.letters.find(letters)
        if start < 0:
            return [passage] if letters in self.body else None  # the experts left the footer out
        found: list[list[int]] = [[]]
        for i in range(start, start + len(letters)):
            if self.outside[i]:
                if found[-1]:
                    found.append([])
            else:
                found[-1].append(self.places[i])
        return [_clean(self.raw[part[0]:part[-1] + 1]) for part in found if len(part) >= min(10, len(letters))]


def _clean(text: str) -> str:
    return " ".join(re.sub("[\u00ad\ufffe\x02]", "-", text.replace("\u200b", "")).split())


def _questions(contract: dict[str, Any], pages: list[str], counts: Counter[str]) -> list[dict[str, Any]]:
    text = _Text(pages)
    questions = []
    for asked in contract["paragraphs"][0]["qas"]:
        kind = asked["id"].rsplit("__", 1)[1]
        if not asked["answers"]:
            counts["questions dropped: no answer"] += 1
            continue
        if kind in LEFT_OUT:
            counts["questions dropped: name or date"] += 1
            continue
        found: dict[str, list[str]] = {}
        for answer in asked["answers"]:
            passage = _clean(answer["text"])
            if len(passage) > LONGEST:
                counts["passages dropped: too long"] += 1
            elif len(_letters(passage)) < SHORTEST:
                counts["passages dropped: too short"] += 1
            elif passage.endswith(":"):
                counts["passages dropped: only leads in to a list"] += 1
            elif not (parts := text.parts(passage)):
                counts["passages dropped: not in the PDF"] += 1
            else:
                counts["passages split at a page break"] += len(parts) > 1
                found.setdefault(_letters(passage), parts)
        counts["passages"] += len(found)
        if not found:
            counts["questions dropped: no usable passage"] += 1
            continue
        evidence = list(found.values())
        questions.append({
            "id": f"{_id(contract['title'])}/{kind}", "question": QUESTIONS[kind], "kind": kind,
            **({"evidence": evidence[0]} if len(evidence) == 1 else {"any_of": evidence})})
    return questions


if __name__ == "__main__":
    fetch()
