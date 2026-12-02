"""Heuristic parser for IEEE-style reference-list entries into structured
fields (authors, title, venue, year, DOI, pages, volume). IEEE references
are not a single rigid grammar in practice, so this is pattern-matching
over the common shapes, not a formal grammar parser - gaps are left blank
rather than guessed.
"""
from __future__ import annotations

import re

from nermai.models import ReferenceRecord, new_id

LEADING_MARKER_RE = re.compile(r"^\s*\[\s*(\d+)\s*\]\s*")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s,;\"'>\]]+", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s,;\"'>\]]+")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
VOLUME_RE = re.compile(r"\bvol\.?\s*([0-9]+[A-Za-z]?)", re.IGNORECASE)
ISSUE_RE = re.compile(r"\bno\.?\s*([0-9]+)", re.IGNORECASE)
PAGES_RE = re.compile(r"\bpp\.?\s*([0-9]+\s*[-–]\s*[0-9]+|\d+)", re.IGNORECASE)
QUOTE_PAIRS = [('"', '"'), ("“", "”"), ("'", "'")]


def _extract_quoted_title(text: str) -> tuple[str | None, str, str]:
    """Returns (title, text_before, text_after) for the first quoted span found."""
    for open_q, close_q in QUOTE_PAIRS:
        start = text.find(open_q)
        if start == -1:
            continue
        end = text.find(close_q, start + 1)
        if end == -1:
            continue
        return text[start + 1 : end].strip(), text[:start], text[end + 1 :]
    return None, text, ""


def _split_authors(author_blob: str) -> list[str]:
    blob = author_blob.strip().rstrip(",").strip()
    if not blob:
        return []
    blob = re.sub(r"\band\b", ",", blob, flags=re.IGNORECASE)
    parts = [p.strip() for p in blob.split(",") if p.strip()]
    return parts


def parse_single_reference(raw: str, order: int) -> ReferenceRecord:
    text = raw.strip()
    m = LEADING_MARKER_RE.match(text)
    if m:
        order = int(m.group(1))
        text = text[m.end() :]

    doi_match = DOI_RE.search(text)
    doi = doi_match.group(0).rstrip(".,;") if doi_match else None

    url_match = URL_RE.search(text)
    url = url_match.group(0).rstrip(".,;") if url_match else None

    title, before, after = _extract_quoted_title(text)
    if title:
        title = title.strip().rstrip(",.;")

    authors = _split_authors(before) if title else []

    venue = None
    if title:
        venue_part = after
        # cut the venue off before volume/issue/page/year numeric details
        cut_points = [
            r.search(venue_part).start()
            for r in (VOLUME_RE, ISSUE_RE, PAGES_RE, YEAR_RE)
            if r.search(venue_part)
        ]
        if cut_points:
            venue_part = venue_part[: min(cut_points)]
        venue_part = re.sub(r"^\s*in\s+", "", venue_part, flags=re.IGNORECASE)
        venue = venue_part.strip(" ,.;—-") or None

    years = YEAR_RE.findall(text)
    year = None
    if years:
        # YEAR_RE captures only the century group; re-find full matches for the actual year string
        full_years = re.findall(r"\b(?:19|20)\d{2}\b", text)
        year = full_years[-1] if full_years else None

    vol_match = VOLUME_RE.search(text)
    issue_match = ISSUE_RE.search(text)
    pages_match = PAGES_RE.search(text)

    volume = vol_match.group(1) if vol_match else None
    if issue_match:
        volume = f"{volume}({issue_match.group(1)})" if volume else f"no. {issue_match.group(1)}"
    pages = pages_match.group(1) if pages_match else None

    return ReferenceRecord(
        ref_id=new_id("ref"),
        raw_text=raw.strip(),
        order_in_list=order,
        authors=authors,
        title=title,
        venue=venue,
        year=year,
        doi=doi,
        url=url,
        pages=pages,
        volume=volume,
    )


def parse_reference_list(raw_entries: list[str]) -> list[ReferenceRecord]:
    return [parse_single_reference(raw, i + 1) for i, raw in enumerate(raw_entries)]
