"""
Opens a Word file and hands out the few parts that hold its text.

A DOCX is a ZIP archive with dozens of parts: pictures, themes, thumbnails. A
missing picture or a broken link must not make the text unreadable, so only the
parts needed here are opened.
"""

from __future__ import annotations

import posixpath
import zipfile
from typing import Any, BinaryIO, Union
from urllib.parse import unquote

from lxml import etree

#: "Strict" files (ISO 29500, an option in Word's Save As) use other names for
#: the same things.
_STRICT = {
    b"http://purl.oclc.org/ooxml/wordprocessingml/main":
        b"http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    b"http://purl.oclc.org/ooxml/officeDocument/math":
        b"http://schemas.openxmlformats.org/officeDocument/2006/math",
}

_NAMESPACES = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def qn(name: str) -> str:
    """``w:p`` as lxml spells it."""
    prefix, local = name.split(":")
    return f"{{{_NAMESPACES[prefix]}}}{local}"


class UnreadableWordFile(ValueError):
    """The file is not a Word document, or its content cannot be read."""

    def __init__(self) -> None:
        super().__init__(
            "This file cannot be read as DOCX. It may be damaged, password "
            "protected, or an old .doc file saved under another name."
        )


def _parse(data: bytes) -> Any:
    if b"purl.oclc.org/ooxml" in data:
        for strict, usual in _STRICT.items():
            data = data.replace(strict, usual)
    # Entities stay unresolved: a document must not read files or the network.
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    return etree.fromstring(data, parser)


class WordFile:
    """The text parts of a Word file as XML. Parts it lacks are None."""

    def __init__(self, file: Union[str, BinaryIO]):
        try:
            with zipfile.ZipFile(file) as archive:
                names = {name.lower(): name for name in archive.namelist()}
                self._read_parts(archive, names)
        except (zipfile.BadZipFile, etree.XMLSyntaxError, KeyError, EOFError,
                NotImplementedError, RuntimeError, OSError) as error:
            if isinstance(error, FileNotFoundError):
                raise
            raise UnreadableWordFile() from error
        if self.document is None or self.document.find(qn("w:body")) is None:
            raise UnreadableWordFile()

    def _read_parts(self, archive: zipfile.ZipFile, names: dict[str, str]) -> None:
        def read(path: str | None) -> Any:
            name = names.get(path.lower().lstrip("/")) if path else None
            return _parse(archive.read(name)) if name else None

        main = self._targets(read("_rels/.rels"), "").get("officeDocument", ["word/document.xml"])[0]
        folder, name = posixpath.split(main)
        targets = self._targets(read(f"{folder}/_rels/{name}.rels"), folder)

        def part(kind: str) -> Any:
            return read(targets[kind][0]) if kind in targets else None

        self.document = read(main)
        self.styles = part("styles")
        self.numbering = part("numbering")
        self.footnotes = part("footnotes")
        self.endnotes = part("endnotes")
        page_parts = [read(path) for kind in ("header", "footer") for path in targets.get(kind, [])]
        self.headers_and_footers = [root for root in page_parts if root is not None]

    @staticmethod
    def _targets(relationships: Any, folder: str) -> dict[str, list[str]]:
        """Paths of the related parts by the last word of their type."""
        found: dict[str, list[str]] = {}
        for relationship in relationships if relationships is not None else ():
            target = relationship.get("Target")
            if not target or relationship.get("TargetMode") == "External":
                continue
            path = target if target.startswith("/") else posixpath.join(folder, target)
            kind = (relationship.get("Type") or "").rsplit("/", 1)[-1]
            found.setdefault(kind, []).append(posixpath.normpath(unquote(path)).lstrip("/"))
        return found
