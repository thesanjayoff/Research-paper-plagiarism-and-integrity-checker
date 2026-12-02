"""DOCX hidden/deceptive-content scanner: hidden ("vanish") text, tiny
fonts, white text color, zero-width characters, homoglyphs, embedded
AI-reviewer instructions, tracked changes/comments, and metadata that
might leak information a "clean export" would remove.
"""
from __future__ import annotations

import docx
from docx.oxml.ns import qn
from lxml import etree

from nermai.hidden.common import find_ai_instructions, find_zero_width_chars
from nermai.hidden.homoglyph import detect_homoglyphs
from nermai.models import HiddenContentFinding, HiddenContentKind, SourceLocation, new_id

TINY_FONT_HALF_PT = 10  # w:sz is in half-points; 10 = 5pt
WNS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _run_text(run_el) -> str:
    return "".join(t.text or "" for t in run_el.findall(f".//{WNS}t"))


def scan_docx_hidden_content(path: str) -> list[HiddenContentFinding]:
    findings: list[HiddenContentFinding] = []
    document = docx.Document(path)

    for p_idx, paragraph in enumerate(document.paragraphs):
        for run in paragraph.runs:
            rpr = run._element.find(f"{WNS}rPr")
            text = run.text
            if not text:
                continue
            if rpr is not None:
                if rpr.find(f"{WNS}vanish") is not None:
                    findings.append(HiddenContentFinding(
                        finding_id=new_id("hidden"), kind=HiddenContentKind.WHITE_OR_NEAR_BACKGROUND_TEXT,
                        description="Run formatted as hidden text (Word's 'Hidden' character attribute, w:vanish).",
                        location=SourceLocation(path, line=p_idx), preview=text[:120], severity="warning",
                    ))
                sz = rpr.find(f"{WNS}sz")
                if sz is not None:
                    try:
                        half_pt = int(sz.get(f"{WNS}val"))
                    except (TypeError, ValueError):
                        half_pt = None
                    if half_pt is not None and half_pt <= TINY_FONT_HALF_PT:
                        findings.append(HiddenContentFinding(
                            finding_id=new_id("hidden"), kind=HiddenContentKind.TINY_FONT,
                            description=f"Run at {half_pt / 2:.1f}pt font size.",
                            location=SourceLocation(path, line=p_idx), preview=text[:120], severity="warning",
                        ))
                color = rpr.find(f"{WNS}color")
                if color is not None and (color.get(f"{WNS}val") or "").upper() in ("FFFFFF", "FFF", "FEFEFE"):
                    findings.append(HiddenContentFinding(
                        finding_id=new_id("hidden"), kind=HiddenContentKind.WHITE_OR_NEAR_BACKGROUND_TEXT,
                        description="Run formatted with white (or near-white) font color.",
                        location=SourceLocation(path, line=p_idx), preview=text[:120], severity="warning",
                    ))

            for pos in find_zero_width_chars(text):
                findings.append(HiddenContentFinding(
                    finding_id=new_id("hidden"), kind=HiddenContentKind.ZERO_WIDTH_CHARACTERS,
                    description="A zero-width Unicode character was found in this run.",
                    location=SourceLocation(path, line=p_idx), preview=text[max(0, pos - 30): pos + 30], severity="warning",
                ))
            for cp, orig, latin, script in detect_homoglyphs(text):
                findings.append(HiddenContentFinding(
                    finding_id=new_id("hidden"), kind=HiddenContentKind.HOMOGLYPH_SUBSTITUTION,
                    description=f"Character U+{ord(orig):04X} ({script}) looks like Latin '{latin}' but is a different codepoint.",
                    location=SourceLocation(path, line=p_idx), preview=text[max(0, cp - 30): cp + 30], severity="warning",
                ))
        for phrase, start, end in find_ai_instructions(paragraph.text):
            findings.append(HiddenContentFinding(
                finding_id=new_id("hidden"), kind=HiddenContentKind.EMBEDDED_AI_INSTRUCTION,
                description=f"Text resembling an instruction aimed at an AI reviewer/tool: \"{phrase}\".",
                location=SourceLocation(path, line=p_idx),
                preview=paragraph.text[max(0, start - 40): end + 40], severity="warning",
            ))

    try:
        body_xml = document.element.body
        for tag, kind_desc in ((f"{WNS}ins", "tracked insertion"), (f"{WNS}del", "tracked deletion")):
            for el in body_xml.iter(tag):
                author = el.get(f"{WNS}author", "unknown")
                when = el.get(f"{WNS}date", "unknown date")
                text = "".join(t.text or "" for t in el.findall(f".//{WNS}t")) or "[deleted text]"
                findings.append(HiddenContentFinding(
                    finding_id=new_id("hidden"), kind=HiddenContentKind.TRACKED_CHANGE_OR_COMMENT,
                    description=f"Unaccepted {kind_desc} by {author} on {when} - may leak authorship/editing history.",
                    location=SourceLocation(path), preview=text[:120], severity="info",
                ))
    except Exception:
        pass

    try:
        comments_part = document.part.package.part_related_by(
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
        )
        root = etree.fromstring(comments_part.blob)
        for c in root.findall(f".//{WNS}comment"):
            author = c.get(f"{WNS}author", "unknown")
            text = "".join(t.text or "" for t in c.findall(f".//{WNS}t"))
            findings.append(HiddenContentFinding(
                finding_id=new_id("hidden"), kind=HiddenContentKind.TRACKED_CHANGE_OR_COMMENT,
                description=f"Document comment by {author} - may contain private notes not meant for reviewers.",
                location=SourceLocation(path), preview=text[:120], severity="info",
            ))
    except Exception:
        pass

    cp = document.core_properties
    meta_bits = []
    if cp.author:
        meta_bits.append(f"author: {cp.author}")
    if cp.last_modified_by and cp.last_modified_by != cp.author:
        meta_bits.append(f"last modified by: {cp.last_modified_by}")
    if cp.comments:
        meta_bits.append(f"document 'comments' property: {cp.comments}")
    if meta_bits:
        findings.append(HiddenContentFinding(
            finding_id=new_id("hidden"), kind=HiddenContentKind.SUSPICIOUS_METADATA,
            description="Document metadata that a clean export would remove: " + "; ".join(meta_bits),
            location=SourceLocation(path), preview="; ".join(meta_bits), severity="info",
        ))

    return findings
