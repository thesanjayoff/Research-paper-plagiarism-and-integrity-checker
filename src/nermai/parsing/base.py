"""Shared helpers for every format parser: citation marker detection, heading
recognition, and the abstract Parser interface. Every parser produces the
same ParsedDocument shape so the rest of the pipeline never branches on format.
"""
from __future__ import annotations

import regex

from nermai.models import ParsedDocument

# IEEE-style bracketed numeric citation markers: [1], [1]-[3], [1], [2],[12, 14]
CITATION_MARKER_RE = regex.compile(r"\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\]")

# Author-year style, as a secondary pattern for non-IEEE drafts: (Smith, 2020), (Smith and Lee, 2019; Doe, 2021)
AUTHOR_YEAR_RE = regex.compile(
    r"\(([A-Z][A-Za-z\-À-ɏ]+(?:\s(?:and|&)\s[A-Z][A-Za-z\-]+|\set\sal\.)?,\s\d{4}[a-z]?(?:;\s?[A-Z][A-Za-z\-]+.*?\d{4}[a-z]?)*)\)"
)

HEADING_NUMBER_RE = regex.compile(
    r"^\s*(?:[IVXLC]+|[0-9]+(?:\.[0-9]+)*)[\.\)]?\s+[A-Z][A-Za-z0-9 ,\-:/&']{2,80}\s*$"
)

KNOWN_SECTION_HEADINGS = {
    "abstract",
    "introduction",
    "related work",
    "background",
    "methodology",
    "methods",
    "materials and methods",
    "proposed method",
    "system model",
    "experiments",
    "experimental results",
    "results",
    "results and discussion",
    "discussion",
    "evaluation",
    "conclusion",
    "conclusions",
    "conclusion and future work",
    "acknowledgment",
    "acknowledgments",
    "acknowledgement",
    "acknowledgements",
    "references",
    "appendix",
}


def extract_citation_markers(text: str) -> list[str]:
    markers = [m.group(0) for m in CITATION_MARKER_RE.finditer(text)]
    markers += [m.group(0) for m in AUTHOR_YEAR_RE.finditer(text)]
    return markers


def looks_like_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 90:
        return False
    if stripped.lower().rstrip(".:") in KNOWN_SECTION_HEADINGS:
        return True
    if HEADING_NUMBER_RE.match(stripped):
        return True
    return False


class ParseError(Exception):
    """Raised when a document cannot be safely or meaningfully parsed."""


class Parser:
    """Abstract base: every format-specific parser implements .parse()."""

    def parse(self, path: str) -> ParsedDocument:  # pragma: no cover - interface
        raise NotImplementedError
