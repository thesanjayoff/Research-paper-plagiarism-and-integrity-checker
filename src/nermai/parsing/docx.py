"""DOCX parser built on python-docx, with direct XML access for footnotes.

Location mapping uses paragraph index as the "line" number (Word documents
do not expose true page numbers without rendering/layout, which we do not
do here) - this limitation is called out in the report's "what this report
cannot see" panel.
"""
from __future__ import annotations

from pathlib import Path

import docx
from docx.oxml.ns import qn

from nermai.models import ParsedDocument, ParserKind, SectionType, SourceLocation, Span, new_id
from nermai.parsing.base import Parser, ParseError, extract_citation_markers, looks_like_heading

REFERENCE_HEADINGS = {"references", "bibliography"}
ACK_HEADINGS = {"acknowledgment", "acknowledgments", "acknowledgement", "acknowledgements"}
ABSTRACT_HEADINGS = {"abstract"}
KEYWORD_HEADINGS = {"index terms", "keywords"}


def _style_name(paragraph) -> str:
    try:
        return (paragraph.style.name or "").lower()
    except Exception:
        return ""


def _has_math(paragraph) -> bool:
    return paragraph._p.findall(qn("m:oMath")) != [] or paragraph._p.findall(qn("m:oMathPara")) != []


class DOCXParser(Parser):
    def parse(self, path: str) -> ParsedDocument:
        p = Path(path)
        try:
            document = docx.Document(str(p))
        except Exception as exc:  # malformed docx
            raise ParseError(f"Could not open DOCX file: {exc}") from exc

        doc = ParsedDocument(doc_id=new_id("doc"), source_path=str(p), parser=ParserKind.DOCX)

        current_mode = "body"  # body | references | acknowledgment | abstract | keywords
        order = 0

        for idx, paragraph in enumerate(document.paragraphs):
            text = paragraph.text.strip()
            style = _style_name(paragraph)
            location = SourceLocation(file_path=str(p), line=idx)

            if not text:
                if _has_math(paragraph):
                    doc.spans.append(
                        Span(new_id("span"), "[equation]", SectionType.EQUATION, location, order_index=order)
                    )
                    order += 1
                continue

            is_heading_style = style.startswith("heading") or style == "title"
            normalized = text.lower().rstrip(".:")

            if is_heading_style or looks_like_heading(text):
                if doc.title is None and (style == "title" or idx < 3):
                    doc.title = text[:300]
                if normalized in REFERENCE_HEADINGS:
                    current_mode = "references"
                elif normalized in ACK_HEADINGS:
                    current_mode = "acknowledgment"
                elif normalized in ABSTRACT_HEADINGS:
                    current_mode = "abstract"
                elif normalized in KEYWORD_HEADINGS:
                    current_mode = "keywords"
                else:
                    current_mode = "body"
                doc.spans.append(
                    Span(new_id("span"), text, SectionType.HEADING, location, order_index=order)
                )
                order += 1
                continue

            if "caption" in style:
                doc.spans.append(
                    Span(new_id("span"), text, SectionType.CAPTION, location, order_index=order)
                )
                order += 1
                continue

            if "quote" in style:
                doc.spans.append(
                    Span(
                        new_id("span"), text, SectionType.QUOTE, location,
                        citation_markers=extract_citation_markers(text), is_quoted=True, order_index=order,
                    )
                )
                order += 1
                continue

            section_map = {
                "references": SectionType.REFERENCE_LIST,
                "acknowledgment": SectionType.ACKNOWLEDGMENT,
                "abstract": SectionType.ABSTRACT,
                "keywords": SectionType.INDEX_TERMS,
                "body": SectionType.BODY,
            }
            section = section_map[current_mode]
            doc.spans.append(
                Span(
                    span_id=new_id("span"),
                    text=text,
                    section=section,
                    location=location,
                    citation_markers=extract_citation_markers(text),
                    order_index=order,
                )
            )
            if section == SectionType.REFERENCE_LIST:
                doc.reference_entries_raw.append(text)
            order += 1

        # Captions in tables (simple pass over table cell text with "Caption" style not generally present,
        # so we treat first row of tables as potential structured content only if explicitly styled - skipped
        # for v1; documented as a limitation).

        # Footnotes live in a separate XML part; access via python-docx internals.
        try:
            footnotes_part = document.part.package.part_related_by(
                "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes"
            )
            from lxml import etree

            xml = footnotes_part.blob
            root = etree.fromstring(xml)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for fn in root.findall("w:footnote", ns):
                fn_id = fn.get(qn("w:id"))
                if fn_id in ("-1", "0"):
                    continue
                texts = [t.text or "" for t in fn.findall(".//w:t", ns)]
                joined = "".join(texts).strip()
                if joined:
                    doc.spans.append(
                        Span(
                            new_id("span"), joined, SectionType.FOOTNOTE,
                            SourceLocation(file_path=str(p), line=None), order_index=order,
                        )
                    )
                    order += 1
        except Exception:
            doc.warnings.append("Could not read footnotes part (document may have none).")

        doc.metadata["core_properties"] = {
            "author": document.core_properties.author,
            "created": str(document.core_properties.created) if document.core_properties.created else None,
            "modified": str(document.core_properties.modified) if document.core_properties.modified else None,
            "last_modified_by": document.core_properties.last_modified_by,
        }

        if doc.title is None and doc.spans:
            doc.title = doc.spans[0].text[:120]
        return doc
