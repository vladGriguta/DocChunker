"""Says which tracked changes of a Word file are still waiting for a decision.

The chunks show a file as if every change were accepted. Someone who reads a
contract also has to know that a number in it was never agreed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from docchunker.processors.docx_package import WordFile, qn

_SHOWN = 10


def _quoted(element: Any) -> str:
    texts = element.iter(qn("w:t"), qn("w:delText"))
    text = " ".join("".join(t.text or "" for t in texts).split())
    return f'"{text[:57]}..."' if len(text) > 60 else f'"{text}"' if text else ""


def pending_changes(path: str | Path) -> str | None:
    """A sentence on the tracked changes in the text of a Word file, or None without any."""
    word_file = WordFile(str(path))
    changes = []
    for root in (word_file.document, word_file.footnotes, word_file.endnotes):
        for element in root.iter(qn("w:ins"), qn("w:del")) if root is not None else ():
            text = _quoted(element)  # without text it is only a paragraph mark or a table row
            if text:
                changes.append(f"{'added' if element.tag == qn('w:ins') else 'removed'} {text}")
    if not changes:
        return None
    more = f", and {len(changes) - _SHOWN} more" if len(changes) > _SHOWN else ""
    return ("This file has tracked changes that nobody accepted or rejected yet. The text is shown as if "
            f"they were accepted: {', '.join(changes[:_SHOWN])}{more}.")
