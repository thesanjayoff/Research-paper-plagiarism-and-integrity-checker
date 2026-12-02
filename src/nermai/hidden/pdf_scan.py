"""PDF hidden/deceptive-content scanner: white-or-near-background text,
tiny fonts, text positioned off the visible page, text whose bounding box
is fully covered by an image block, zero-width characters, homoglyph
substitutions, embedded text aimed at AI reviewers, and suspicious
metadata/comments. Every finding carries its page and a short preview so
the writer can go look at it directly.
"""
from __future__ import annotations

import statistics

import pymupdf as fitz

from nermai.hidden.common import find_ai_instructions, find_zero_width_chars
from nermai.hidden.homoglyph import detect_homoglyphs
from nermai.models import HiddenContentFinding, HiddenContentKind, SourceLocation, new_id

TINY_FONT_PT = 5.0
NEAR_WHITE_LUMINANCE = 0.92


def _luminance(color_int: int) -> float:
    r = ((color_int >> 16) & 255) / 255.0
    g = ((color_int >> 8) & 255) / 255.0
    b = (color_int & 255) / 255.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contains(outer: tuple, inner: tuple, tol: float = 2.0) -> bool:
    return (
        outer[0] - tol <= inner[0] and outer[1] - tol <= inner[1]
        and outer[2] + tol >= inner[2] and outer[3] + tol >= inner[3]
    )


def scan_pdf_hidden_content(path: str) -> list[HiddenContentFinding]:
    findings: list[HiddenContentFinding] = []
    fdoc = fitz.open(path)

    meta = dict(fdoc.metadata or {})
    suspicious_meta_bits = []
    if meta.get("producer") and "latex" not in meta["producer"].lower() and meta.get("creator"):
        pass  # normal; not inherently suspicious
    if not meta.get("author"):
        suspicious_meta_bits.append("no author recorded")
    if meta.get("creationDate") and meta.get("modDate") and meta["creationDate"] != meta["modDate"]:
        suspicious_meta_bits.append(f"created {meta['creationDate']}, modified {meta['modDate']}")
    if suspicious_meta_bits:
        findings.append(HiddenContentFinding(
            finding_id=new_id("hidden"), kind=HiddenContentKind.SUSPICIOUS_METADATA,
            description="Document metadata: " + "; ".join(suspicious_meta_bits) + f" (producer: {meta.get('producer', 'unknown')}).",
            location=SourceLocation(file_path=path), preview=str(meta), severity="info",
        ))

    for page_idx in range(fdoc.page_count):
        page = fdoc[page_idx]
        data = page.get_text("dict")
        page_rect = page.rect
        text_blocks = [b for b in data.get("blocks", []) if b.get("type") == 0]
        image_blocks = [b for b in data.get("blocks", []) if b.get("type") == 1]

        sizes = [
            s["size"] for b in text_blocks for line in b.get("lines", []) for s in line.get("spans", [])
            if s.get("text", "").strip()
        ]
        median_size = statistics.median(sizes) if sizes else 10.0

        page_text_parts = []
        for b in text_blocks:
            for line in b.get("lines", []):
                for span in line.get("spans", []):
                    text = span.get("text", "")
                    if not text.strip():
                        continue
                    page_text_parts.append(text)
                    bbox = tuple(span.get("bbox", b["bbox"]))
                    size = span.get("size", median_size)
                    color_int = span.get("color", 0)

                    if size < TINY_FONT_PT or (median_size and size < median_size * 0.4):
                        findings.append(HiddenContentFinding(
                            finding_id=new_id("hidden"), kind=HiddenContentKind.TINY_FONT,
                            description=f"Text at {size:.1f}pt (page median is {median_size:.1f}pt).",
                            location=SourceLocation(path, page=page_idx + 1, bbox=bbox),
                            preview=text[:120], severity="warning",
                        ))

                    if _luminance(color_int) >= NEAR_WHITE_LUMINANCE:
                        findings.append(HiddenContentFinding(
                            finding_id=new_id("hidden"), kind=HiddenContentKind.WHITE_OR_NEAR_BACKGROUND_TEXT,
                            description="Text color is white or very close to a typical white page background.",
                            location=SourceLocation(path, page=page_idx + 1, bbox=bbox),
                            preview=text[:120], severity="warning",
                        ))

                    if (
                        bbox[2] < 0 or bbox[3] < 0
                        or bbox[0] > page_rect.width or bbox[1] > page_rect.height
                    ):
                        findings.append(HiddenContentFinding(
                            finding_id=new_id("hidden"), kind=HiddenContentKind.OFF_PAGE_TEXT,
                            description="Text's bounding box falls entirely outside the visible page area.",
                            location=SourceLocation(path, page=page_idx + 1, bbox=bbox),
                            preview=text[:120], severity="warning",
                        ))

                    for img in image_blocks:
                        if _contains(tuple(img["bbox"]), bbox):
                            findings.append(HiddenContentFinding(
                                finding_id=new_id("hidden"), kind=HiddenContentKind.TEXT_BEHIND_IMAGE,
                                description="Text's bounding box is fully covered by an image block on the same page "
                                "(approximate - PDF draw order is not always recoverable).",
                                location=SourceLocation(path, page=page_idx + 1, bbox=bbox),
                                preview=text[:120], severity="info",
                            ))
                            break

        page_text = "".join(page_text_parts)

        for pos in find_zero_width_chars(page_text):
            findings.append(HiddenContentFinding(
                finding_id=new_id("hidden"), kind=HiddenContentKind.ZERO_WIDTH_CHARACTERS,
                description="A zero-width Unicode character was found in the extracted text.",
                location=SourceLocation(path, page=page_idx + 1),
                preview=page_text[max(0, pos - 30): pos + 30], severity="warning",
            ))

        for pos, orig, latin, script in detect_homoglyphs(page_text):
            findings.append(HiddenContentFinding(
                finding_id=new_id("hidden"), kind=HiddenContentKind.HOMOGLYPH_SUBSTITUTION,
                description=f"Character U+{ord(orig):04X} ({script}) looks like Latin '{latin}' but is a different codepoint.",
                location=SourceLocation(path, page=page_idx + 1),
                preview=page_text[max(0, pos - 30): pos + 30], severity="warning",
            ))

        for phrase, start, end in find_ai_instructions(page_text):
            findings.append(HiddenContentFinding(
                finding_id=new_id("hidden"), kind=HiddenContentKind.EMBEDDED_AI_INSTRUCTION,
                description=f"Text resembling an instruction aimed at an AI reviewer/tool: \"{phrase}\".",
                location=SourceLocation(path, page=page_idx + 1),
                preview=page_text[max(0, start - 40): end + 40], severity="warning",
            ))

        try:
            for annot in page.annots() or []:
                findings.append(HiddenContentFinding(
                    finding_id=new_id("hidden"), kind=HiddenContentKind.TRACKED_CHANGE_OR_COMMENT,
                    description=f"PDF annotation/comment of type '{annot.type[1]}' on this page.",
                    location=SourceLocation(path, page=page_idx + 1),
                    preview=(annot.info.get("content", "") or "")[:120], severity="info",
                ))
        except Exception:
            pass

    return findings
