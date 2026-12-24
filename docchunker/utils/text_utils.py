"""
Text processing utilities for document chunking.
"""

from __future__ import annotations

import os
import re
import unicodedata
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

#: Abbreviations that end in a dot without ending the sentence, common in
#: contracts, laws and reports. "etc." is left out: it often does end one.
ABBREVIATIONS = frozenset("""
    al alin anm ap approx aprox apdo art av avv bd bl buchst bzw ca cap cca cf ch chap
    cit cl co corp dept dl dna dott dr dra ed env et evtl ex ext fig figs fr ggf gen
    hr inc incl ing inkl jr jud kap lin lit loc lt ltd max mil min mio mld mme mr mrd
    mrs ms mun no nos np nr num núm obs op pag pagg pág págs par para paras pct pkt poz
    pp prof ref refs resp sc sched sec secț sig sog sr sra sf st str tab tel tj tzw ul
    urm ust vgl vol vs ziff zzgl éd eq abs aufl
""".split())

#: German writes ordinals with a dot: "24. Dezember", "3. Kapitel".
_AFTER_ORDINAL = frozenset("""
    januar februar märz april mai juni juli august september oktober november dezember
    jan feb mär apr jun jul aug sep sept okt nov dez kapitel abschnitt absatz auflage
    jahrhundert quartal halbjahr ausgabe teil senat kammer
""".split())

#: "Page 3 of 12" and the like, in a few languages, but not a phone number.
PAGE_NUMBER = re.compile(
    r"^(?!\(?[+0](?:[\s()-]*\d){8})(?:page|pagina|pag|seite|p|of|din|von|de|sur|str|\W|\d)+$", re.IGNORECASE)

_POSSIBLE_END = re.compile(r"[.!?…][\"'”’»)\]]*\s+|\n+")
_CLAUSE_END = re.compile(r"[;:,]\s+|\s[–-]\s+")


def get_file_extension(file_path: str | Path) -> str:
    return os.path.splitext(file_path)[1].lower()[1:]


def normalize_whitespace(text: str) -> str:
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'\n+', '\n\n', text)
    return text.strip()


# Letters that Unicode does not split into a base letter and a mark.
_LETTERS = str.maketrans({
    "ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "đ": "d", "ð": "d",
    "þ": "th", "ı": "i", "ŋ": "n", "ħ": "h",
})


@lru_cache(maxsize=100_000)
def _fold_word(word: str) -> str:
    decomposed = unicodedata.normalize("NFKD", word.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).translate(_LETTERS)


def fold_text(text: str) -> str:
    """Lower case without diacritics, so that people who type "conditii",
    "condiții" or "condiţii" (the old keyboard letters) mean the same word."""
    return " ".join(_fold_word(word) for word in text.split())


def _dot_goes_on(text: str, dot: int, following: int) -> bool:
    """Whether the dot at a position belongs to the word before it."""
    before = re.search(r"(^|\n)?\s*(\w+)$", text[max(0, dot - 30):dot])
    if before is None:
        return False
    token = before.group(2)
    if token.isdigit():
        after = re.match(r"\w+", text[following:following + 20])
        starts_line = before.group(1) is not None and (dot <= 30 or before.group(1) == "\n")
        return starts_line or after is not None and after.group().lower() in _AFTER_ORDINAL
    return len(token) == 1 or token.lower() in ABBREVIATIONS  # "J. Smith", "e.g.", "art."


def sentence_ends(text: str) -> list[int]:
    """Positions right after each sentence or line, not fooled by "art. 75"."""
    ends = []
    for match in _POSSIBLE_END.finditer(text):
        if match.group().startswith(".") and "\n" not in match.group():
            following = text[match.end():match.end() + 1]
            if following.islower() or _dot_goes_on(text, match.start(), match.end()):
                continue
        ends.append(match.end())
    return ends


def split_text(text: str, limit: int) -> list[str]:
    """Cut a text into pieces of at most ``limit`` characters.

    Cuts after a sentence when possible, otherwise after a clause, otherwise
    between two words. A word is cut only when it is longer than ``limit``.
    """
    limit = max(1, limit)
    if len(text) <= limit:
        return [text]
    sentences = sentence_ends(text)
    clauses = [m.end() for m in _CLAUSE_END.finditer(text)]
    spaces = [m.end() for m in re.finditer(r"\s+", text)
              if text[m.start() - 1:m.start()] != "." or not _dot_goes_on(text, m.start() - 1, m.end())]

    def last(positions: list[int], start: int, earliest: int) -> int | None:
        """The last position that fits. Trailing spaces do not count: they are
        stripped from the piece."""
        index = bisect_right(positions, start + limit)
        while index < len(positions) and len(text[start:positions[index]].rstrip()) <= limit:
            index += 1
        return positions[index - 1] if index and positions[index - 1] > earliest else None

    pieces: list[str] = []
    start = 0
    while len(text) - start > limit:
        cut = last(sentences, start, start) or last(clauses, start, start + limit // 2) \
            or last(spaces, start, start) or start + limit
        pieces.append(text[start:cut].strip())
        start = cut
    pieces.append(text[start:].strip())
    return [piece for piece in pieces if piece]


def shorten(text: str, limit: int) -> str:
    """The beginning of a text, cut between words, with "…" when cut."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    head = text[:max(1, limit - 1)]
    if " " in head[limit // 2:]:
        head = head[:head.rindex(" ")]
    return head.rstrip(" ,;:.") + "…"


def extract_keywords(text: str, max_keywords: int = 10) -> list[str]:
    """
    Extract top keywords from text.
    Args:
        text: Input text
        max_keywords: Maximum number of keywords to extract
    Returns:
        List of keywords
    """
    raise NotImplementedError("Keyword extraction is not implemented yet.")


#: Letters of Hebrew, Arabic and the other scripts written from right to left.
_RIGHT_TO_LEFT = "\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff"
_LTR = "0-9A-Za-z\u00c0-\u024f"
_RTL_LETTER = re.compile(f"[{_RIGHT_TO_LEFT}]")
_LTR_LETTER = re.compile("[A-Za-z\u00c0-\u024f]")
_RTL_RUN = re.compile(f"[{_RIGHT_TO_LEFT}](?:[^{_LTR}]*[{_RIGHT_TO_LEFT}])?")
_LTR_WORD = f"[{_LTR}](?:[^\\s{_RIGHT_TO_LEFT}]*[{_LTR}])?[%€$+-]?"
_LTR_RUN = re.compile(f"{_LTR_WORD}(?:\\s(?={_LTR_WORD.replace('0-9', '', 1)}){_LTR_WORD})*")
_MIRRORED = str.maketrans("()[]", ")(][")


def reading_order(line: str) -> str:
    """A line of a page, taken from left to right, in the order it is read.

    On paper Hebrew and Arabic run from right to left, with the numbers and the
    Latin words among them from left to right.
    """
    if not _RTL_LETTER.search(line):
        return line
    if len(_LTR_LETTER.findall(line)) > len(_RTL_LETTER.findall(line)):
        return _RTL_RUN.sub(lambda run: reading_order(run.group()) if run.group() != line else line[::-1], line)
    turned = _LTR_RUN.sub(lambda run: run.group()[::-1], line[::-1])
    # Brackets come as they look on the page, or already as they are read.
    first = re.search(r"[()]", turned)
    return turned.translate(_MIRRORED) if first and first.group() == ")" else turned
