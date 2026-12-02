"""Picks the right parser for a file by extension. This module is the entry
point run inside the sandboxed subprocess (see sandbox.py), so it must stay
importable with no side effects at import time.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from nermai.models import ParsedDocument
from nermai.parsing.base import ParseError

LATEX_EXTENSIONS = {".tex", ".ltx"}
DOCX_EXTENSIONS = {".docx"}
PDF_EXTENSIONS = {".pdf"}
TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}


def parse_file(path: str, password: str | None = None, ocr: bool = False) -> ParsedDocument:
    ext = Path(path).suffix.lower()

    if ext in LATEX_EXTENSIONS:
        from nermai.parsing.latex import LaTeXParser

        return LaTeXParser().parse(path)
    if ext in DOCX_EXTENSIONS:
        from nermai.parsing.docx import DOCXParser

        return DOCXParser().parse(path)
    if ext in PDF_EXTENSIONS:
        from nermai.parsing.pdf import PDFParser

        return PDFParser().parse(path, password=password, ocr=ocr)
    if ext in TEXT_EXTENSIONS:
        from nermai.parsing.plaintext import PlainTextParser

        return PlainTextParser().parse(path)

    raise ParseError(f"Unsupported file type: {ext or '(no extension)'}")
