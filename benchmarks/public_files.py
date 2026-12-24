"""How much of what is visible in a Word file reaches the chunks of a tool.

The files are the public test documents of Apache POI and LibreOffice, two
projects that collect odd and difficult Word files. The reference is the page
as LibreOffice draws it. Needs LibreOffice (``soffice``), pdfplumber and lxml.

    git clone --depth 1 --filter=blob:none --sparse https://github.com/apache/poi files/poi
    git -C files/poi sparse-checkout set test-data/document
    git clone --depth 1 --filter=blob:none --sparse https://github.com/LibreOffice/core files/lo
    git -C files/lo sparse-checkout set sw/qa

    python benchmarks/public_files.py reference files work   # about 10 minutes
    python benchmarks/tools.py docchunker work/docchunker.json --list work/files.txt
    python benchmarks/public_files.py score work docchunker docling ...

What is not running text is removed from the reference, so that no tool wins or
loses by it: page headers and footers, tables of contents, charts, diagrams and
text deleted under track changes.
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
import sys
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
RIGHT_TO_LEFT = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]")
CJK = "\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff"
WORD = re.compile(f"[{CJK}]|[^\\W_{CJK}]+")
FEWEST_WORDS = 20


def only_running_text(source: Path, target: Path) -> None:
    from lxml import etree

    with zipfile.ZipFile(source) as archive:
        document = etree.fromstring(archive.read("word/document.xml"), etree.XMLParser(resolve_entities=False))
        contents = set()
        if "word/styles.xml" in archive.namelist():
            for style in etree.fromstring(archive.read("word/styles.xml")).iter(W + "style"):
                name = style.find(W + "name")
                if name is not None and re.match(r"(toc \d|table of figures)$", name.get(W + "val", "").lower()):
                    contents.add(style.get(W + "styleId"))
        unwanted = []
        for element in document.iter():
            if not isinstance(element.tag, str):
                continue
            if element.tag in (W + "headerReference", W + "footerReference", W + "del", W + "moveFrom"):
                unwanted.append(element)
            elif element.tag in (W + "drawing", W + "object", W + "pict"):
                if any(isinstance(e.tag, str) and ("/chart" in e.tag or "diagram" in e.tag) for e in element.iter()):
                    unwanted.append(element)
            elif element.tag == W + "p" and element.find(f".//{W}sectPr") is None:
                style = element.find(f"{W}pPr/{W}pStyle")
                if style is not None and style.get(W + "val") in contents:
                    unwanted.append(element)
        for element in unwanted:
            if element.getparent() is not None and element.tail is None:
                element.getparent().remove(element)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as copy:
            for item in archive.infolist():
                if item.filename == "word/document.xml":
                    copy.writestr(item, etree.tostring(document, xml_declaration=True, encoding="UTF-8", standalone=True))
                else:
                    copy.writestr(item, archive.read(item))


def reference(files: Path, work: Path) -> None:
    import pdfplumber

    copies, pages = work / "copies", work / "pages"
    copies.mkdir(parents=True, exist_ok=True)
    pages.mkdir(exist_ok=True)
    originals = {}
    for index, path in enumerate(sorted(files.rglob("*.docx"))):
        try:
            only_running_text(path, copies / f"{index:05d}.docx")
            originals[f"{index:05d}"] = str(path)
        except Exception:
            (copies / f"{index:05d}.docx").unlink(missing_ok=True)  # damaged or encrypted
    names = list(originals)
    for start in range(0, len(names), 20):
        batch = [str(copies / f"{name}.docx") for name in names[start:start + 20]]
        for group in (batch, *([one] for one in batch)):  # one by one when the batch hangs
            missing = [one for one in group if not (pages / f"{Path(one).stem}.pdf").exists()]
            if missing:
                try:
                    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(pages), *missing],
                                   capture_output=True, timeout=8 + len(missing))
                except subprocess.TimeoutExpired:
                    pass
    visible = {}
    for name, original in originals.items():
        try:
            with pdfplumber.open(pages / f"{name}.pdf") as pdf:
                if len(pdf.pages) <= 60:
                    visible[original] = "\n".join(
                        " ".join(w["text"] for w in page.extract_words(x_tolerance_ratio=0.15)) for page in pdf.pages)
        except Exception:
            continue
    (work / "visible.json").write_text(json.dumps(visible), encoding="utf-8")
    (work / "files.txt").write_text("\n".join(visible), encoding="utf-8")
    print(len(visible), "files rendered")


def words(text: str) -> Counter[str]:
    decomposed = unicodedata.normalize("NFKD", text).casefold()
    return Counter(WORD.findall("".join(c for c in decomposed if not unicodedata.combining(c))))


def score(work: Path, tools: list[str]) -> None:
    visible = json.loads((work / "visible.json").read_text(encoding="utf-8"))
    expected = {path: words(text) for path, text in visible.items() if not RIGHT_TO_LEFT.search(text)}
    expected = {path: count for path, count in expected.items() if sum(count.values()) >= FEWEST_WORDS}
    total = sum(sum(count.values()) for count in expected.values())
    print(f"{len(expected)} files with at least {FEWEST_WORDS} visible words, {total} words")
    print(f"{'':20}{'not opened':>11}{'words kept':>11}{'files losing > 10%':>20}{'largest chunk':>15}")
    for tool in tools:
        results = json.loads((work / f"{tool}.json").read_text(encoding="utf-8"))
        kept, seen, shares, largest, failed = 0, 0, [], 0, 0
        for path, count in expected.items():
            chunks = results.get(path, {}).get("chunks")
            size = sum(count.values())
            if chunks is None:
                failed += 1
                shares.append(0.0)
                continue
            # Link targets and picture names in Markdown are not visible words.
            text = re.sub(r"!\[[^\]]*\]\([^)]*\)|\]\([^)]*\)", " ", "\n".join(chunks))
            got = words(text)
            found = sum(min(n, got[word]) for word, n in count.items())
            kept, seen = kept + found, seen + size
            shares.append(found / size)
            largest = max([largest, *map(len, chunks)])
        losing = sum(share < 0.9 for share in shares) / len(shares)
        print(f"{tool:20}{failed:11}{100 * kept / seen:10.1f}%{100 * losing:19.1f}%{largest:15}"
              f"   median {100 * statistics.median(shares):.1f}%")


if __name__ == "__main__":
    command, folder, *rest = sys.argv[1:]
    if command == "reference":
        reference(Path(folder), Path(rest[0]))
    else:
        score(Path(folder), rest)
