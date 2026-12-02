"""PyMuPDF-based PDF structure extraction, used when GROBID is not running.

Handles two-column layouts (reading-order reconstruction), hyphenation
repair, and heuristic heading/caption/equation/reference detection based on
font size, boldness, and text patterns. This is deliberately simpler than
GROBID - it trades some structural accuracy for zero extra dependencies.
"""
from __future__ import annotations

import re
import statistics
from pathlib import Path

import pymupdf as fitz  # PyMuPDF (new import name; avoids the deprecated `fitz` alias warning)

from nermai.config import MAX_PAGES
from nermai.models import ParsedDocument, ParserKind, SectionType, SourceLocation, Span, new_id
from nermai.parsing.base import extract_citation_markers, looks_like_heading
from nermai.parsing.base import ParseError

CAPTION_RE = re.compile(r"^(fig(?:ure)?\.?|table)\s*\.?\s*\d+", re.IGNORECASE)
REF_START_RE = re.compile(r"^\[\s*\d+\s*\]")
TRAILING_EQ_NUMBER_RE = re.compile(r"\(\s*\d+(?:\.\d+)?\s*\)\s*$")
MATH_SYMBOL_RE = re.compile(r"[=+∑∫≤≥≠∂∞α-ω\^]")


class EncryptedPDFError(ParseError):
    pass


def _reading_order_blocks(page, page_width: float) -> list[dict]:
    data = page.get_text("dict")
    blocks = [b for b in data.get("blocks", []) if b.get("type") == 0]
    mid_x = page_width / 2.0
    left = [b for b in blocks if (b["bbox"][0] + b["bbox"][2]) / 2 < mid_x]
    right = [b for b in blocks if (b["bbox"][0] + b["bbox"][2]) / 2 >= mid_x]
    # If the "columns" aren't balanced it's probably single-column; fall back to simple top-to-bottom.
    if len(left) < 2 or len(right) < 2:
        return sorted(blocks, key=lambda b: (round(b["bbox"][1], 0), b["bbox"][0]))
    left.sort(key=lambda b: b["bbox"][1])
    right.sort(key=lambda b: b["bbox"][1])
    return left + right


def _median_font_size(blocks: list[dict]) -> float:
    sizes = []
    for b in blocks:
        for line in b.get("lines", []):
            for span in line.get("spans", []):
                if span.get("text", "").strip():
                    sizes.append(span["size"])
    return statistics.median(sizes) if sizes else 10.0


def _dehyphenate(a: str, b: str) -> str:
    if a.endswith("-") and b and b[0].islower():
        return a[:-1] + b
    return a + " " + b


class PDFFallbackParser:
    def parse(self, path: str, password: str | None = None, ocr: bool = False) -> ParsedDocument:
        p = Path(path)
        try:
            fdoc = fitz.open(str(p))
        except Exception as exc:
            raise ParseError(f"Could not open PDF: {exc}") from exc

        if fdoc.is_encrypted:
            if not password or not fdoc.authenticate(password):
                raise EncryptedPDFError("This PDF is password-protected. Provide the password to continue.")

        if fdoc.page_count > MAX_PAGES:
            raise ParseError(f"PDF has {fdoc.page_count} pages, exceeding the safety limit of {MAX_PAGES}.")

        doc = ParsedDocument(doc_id=new_id("doc"), source_path=str(p), parser=ParserKind.PDF_FALLBACK)
        doc.page_count = fdoc.page_count
        doc.metadata["pdf_metadata"] = dict(fdoc.metadata or {})

        order = 0
        in_references = False
        pending_paragraph: list[tuple[str, int, tuple[float, float, float, float]]] = []

        def flush(section: SectionType, heading_path: tuple[str, ...]) -> None:
            nonlocal order
            if not pending_paragraph:
                return
            text = pending_paragraph[0][0]
            for t, _, _ in pending_paragraph[1:]:
                text = _dehyphenate(text, t)
            page_no = pending_paragraph[0][1]
            bbox = pending_paragraph[0][2]
            if text.strip():
                doc.spans.append(
                    Span(
                        span_id=new_id("span"),
                        text=text.strip(),
                        section=section,
                        location=SourceLocation(file_path=str(p), page=page_no, bbox=bbox),
                        citation_markers=extract_citation_markers(text),
                        heading_path=heading_path,
                        order_index=order,
                    )
                )
                if section == SectionType.REFERENCE_LIST:
                    doc.reference_entries_raw.append(text.strip())
                order += 1
            pending_paragraph.clear()

        heading_path: tuple[str, ...] = ()
        no_text_pages = 0

        for page_idx in range(fdoc.page_count):
            page = fdoc[page_idx]
            blocks = _reading_order_blocks(page, page.rect.width)
            median_size = _median_font_size(blocks)
            page_has_text = False

            for b in blocks:
                for line in b.get("lines", []):
                    line_text = "".join(s.get("text", "") for s in line.get("spans", [])).strip()
                    if not line_text:
                        continue
                    page_has_text = True
                    sizes = [s["size"] for s in line.get("spans", []) if s.get("text", "").strip()]
                    flags = [s.get("flags", 0) for s in line.get("spans", []) if s.get("text", "").strip()]
                    is_bold = any(f & 2 ** 1 for f in flags)  # bit 1 = bold in PyMuPDF span flags
                    max_size = max(sizes) if sizes else median_size
                    bbox = tuple(line.get("bbox", b["bbox"]))

                    if CAPTION_RE.match(line_text):
                        flush(SectionType.REFERENCE_LIST if in_references else SectionType.BODY, heading_path)
                        doc.spans.append(
                            Span(new_id("span"), line_text, SectionType.CAPTION,
                                 SourceLocation(str(p), page=page_idx + 1, bbox=bbox), order_index=order)
                        )
                        order += 1
                        continue

                    is_equation_like = (
                        len(line_text) < 60
                        and bool(TRAILING_EQ_NUMBER_RE.search(line_text))
                        and len(MATH_SYMBOL_RE.findall(line_text)) >= 1
                    )
                    if is_equation_like:
                        flush(SectionType.REFERENCE_LIST if in_references else SectionType.BODY, heading_path)
                        doc.spans.append(
                            Span(new_id("span"), line_text[:200], SectionType.EQUATION,
                                 SourceLocation(str(p), page=page_idx + 1, bbox=bbox), order_index=order)
                        )
                        order += 1
                        continue

                    is_heading_like = (
                        looks_like_heading(line_text)
                        or (max_size > median_size * 1.15 and is_bold and len(line_text.split()) <= 12)
                    )
                    is_title_like = (
                        page_idx == 0
                        and doc.title is None
                        and order < 3
                        and max_size > median_size * 1.3
                        and not looks_like_heading(line_text)
                    )
                    if is_title_like:
                        flush(SectionType.BODY, heading_path)
                        doc.title = line_text[:300]
                        doc.spans.append(
                            Span(new_id("span"), line_text, SectionType.TITLE,
                                 SourceLocation(str(p), page=page_idx + 1, bbox=bbox), order_index=order)
                        )
                        order += 1
                        continue

                    if is_heading_like and not in_references:
                        flush(SectionType.BODY, heading_path)
                        heading_path = (line_text,)
                        lname = line_text.lower().rstrip(".:")
                        if lname in ("references", "bibliography"):
                            in_references = True
                        elif lname in ("acknowledgment", "acknowledgments", "acknowledgement", "acknowledgements"):
                            pass
                        doc.spans.append(
                            Span(new_id("span"), line_text, SectionType.HEADING,
                                 SourceLocation(str(p), page=page_idx + 1, bbox=bbox), order_index=order)
                        )
                        order += 1
                        continue

                    if in_references and REF_START_RE.match(line_text):
                        flush(SectionType.REFERENCE_LIST, heading_path)
                        pending_paragraph.append((line_text, page_idx + 1, bbox))
                        continue

                    section = SectionType.REFERENCE_LIST if in_references else SectionType.BODY
                    if heading_path and "acknowledg" in heading_path[-1].lower():
                        section = SectionType.ACKNOWLEDGMENT
                    pending_paragraph.append((line_text, page_idx + 1, bbox))

                flush(SectionType.REFERENCE_LIST if in_references else SectionType.BODY, heading_path)

            if not page_has_text:
                no_text_pages += 1

        flush(SectionType.REFERENCE_LIST if in_references else SectionType.BODY, heading_path)

        if no_text_pages:
            doc.warnings.append(
                f"{no_text_pages} page(s) had no extractable text - likely scanned images. "
                "Enable OCR (--ocr) to include them."
            )
        if not doc.title:
            titled = next((s for s in doc.spans if s.section == SectionType.TITLE), None)
            doc.title = titled.text if titled else (doc.spans[0].text[:120] if doc.spans else None)

        return doc
