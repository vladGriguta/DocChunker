"""Read the numbers that Word generates ("6.3", "(a)") with python-docx alone.

    python examples/word_numbering.py contract.docx

It covers numbered lists and headings, set on the paragraph or in its style.
It does not cover lists restarted with a start override, "legal" numbering and
levels that restart in unusual places. DocChunker handles those as well.
"""

import sys
from collections import defaultdict
from collections.abc import Iterator

from docx import Document
from docx.oxml.ns import qn


def letters(n: int) -> str:
    return chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1)


def roman(n: int) -> str:
    values = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"),
              (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))
    text = ""
    for value, sign in values:
        text, n = text + sign * (n // value), n % value
    return text


FORMATS = {
    "decimal": str,
    "lowerLetter": letters,
    "upperLetter": lambda n: letters(n).upper(),
    "lowerRoman": roman,
    "upperRoman": lambda n: roman(n).upper(),
}


def value(parent, tag: str, default: str = "") -> str:
    child = parent.find(qn(tag)) if parent is not None else None
    return child.get(qn("w:val"), default) if child is not None else default


def list_and_level(paragraph) -> tuple[str, int]:
    """The list a paragraph belongs to: its own setting first, then its styles."""
    places, style = [paragraph._p.pPr], paragraph.style
    while style is not None:
        places.append(style.element.pPr)
        style = style.base_style
    list_id = level = ""
    for place in places:
        settings = place.find(qn("w:numPr")) if place is not None else None
        if settings is not None:
            list_id = list_id or value(settings, "w:numId")
            level = level or value(settings, "w:ilvl")
    return list_id, int(level or 0)


def numbered_paragraphs(path: str) -> Iterator[tuple[str, str]]:
    document = Document(path)
    numbering = document.part.numbering_part.element
    definitions = {
        definition.get(qn("w:abstractNumId")): {
            int(level.get(qn("w:ilvl"))): level for level in definition.findall(qn("w:lvl"))
        }
        for definition in numbering.findall(qn("w:abstractNum"))
    }
    lists = {n.get(qn("w:numId")): value(n, "w:abstractNumId") for n in numbering.findall(qn("w:num"))}
    counters: dict[str, dict[int, int]] = defaultdict(dict)

    for paragraph in document.paragraphs:
        list_id, level = list_and_level(paragraph)
        levels = definitions.get(lists.get(list_id, ""), {})
        if level not in levels:
            yield "", paragraph.text
            continue
        counter = counters[lists[list_id]]
        first = {i: int(value(definition, "w:start", "1")) for i, definition in levels.items()}
        counter[level] = counter.get(level, first[level] - 1) + 1
        for deeper in [i for i in counter if i > level]:
            del counter[deeper]
        label = value(levels[level], "w:lvlText")  # for example "%1.%2"
        for i in range(level + 1):
            if i in levels:
                write = FORMATS.get(value(levels[i], "w:numFmt"), lambda n: "")
                label = label.replace(f"%{i + 1}", write(counter.get(i, first[i])))
        yield label, paragraph.text


if __name__ == "__main__":
    for number, text in numbered_paragraphs(sys.argv[1]):
        print(number, text)
