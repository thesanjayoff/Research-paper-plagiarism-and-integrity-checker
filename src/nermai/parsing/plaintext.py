from __future__ import annotations

from pathlib import Path

from nermai.models import ParsedDocument, ParserKind, SectionType, SourceLocation, Span, new_id
from nermai.parsing.base import Parser, extract_citation_markers, looks_like_heading

MD_HEADING_PREFIX = ("#", "##", "###", "####", "#####")


class PlainTextParser(Parser):
    """Parses plain .txt and .md drafts: paragraph-split body, heuristic headings."""

    def parse(self, path: str) -> ParsedDocument:
        p = Path(path)
        raw = p.read_text(encoding="utf-8", errors="replace")
        lines = raw.splitlines()

        doc = ParsedDocument(doc_id=new_id("doc"), source_path=str(p), parser=ParserKind.PLAINTEXT)

        heading_path: list[str] = []
        in_references = False
        order = 0
        char_offset = 0
        paragraph_lines: list[tuple[str, int, int]] = []  # text, start_line, char_start

        def flush_paragraph() -> None:
            nonlocal order
            if not paragraph_lines:
                return
            text = " ".join(t for t, _, _ in paragraph_lines).strip()
            if text:
                section = SectionType.REFERENCE_LIST if in_references else SectionType.BODY
                span = Span(
                    span_id=new_id("span"),
                    text=text,
                    section=section,
                    location=SourceLocation(
                        file_path=str(p),
                        line=paragraph_lines[0][1],
                        char_start=paragraph_lines[0][2],
                        char_end=paragraph_lines[0][2] + len(text),
                    ),
                    citation_markers=extract_citation_markers(text),
                    heading_path=tuple(heading_path),
                    order_index=order,
                )
                doc.spans.append(span)
                if in_references:
                    doc.reference_entries_raw.append(text)
                order += 1
            paragraph_lines.clear()

        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            is_md_heading = stripped.startswith(MD_HEADING_PREFIX) and " " in stripped
            if is_md_heading:
                flush_paragraph()
                title = stripped.lstrip("#").strip()
                heading_path = [title]
                if title.lower().rstrip(".:") in ("references", "bibliography"):
                    in_references = True
                else:
                    in_references = False
                doc.spans.append(
                    Span(
                        span_id=new_id("span"),
                        text=title,
                        section=SectionType.HEADING,
                        location=SourceLocation(file_path=str(p), line=idx, char_start=char_offset),
                        heading_path=tuple(heading_path),
                        order_index=order,
                    )
                )
                order += 1
            elif looks_like_heading(stripped) and not stripped.startswith(("[", "(")):
                flush_paragraph()
                heading_path = [stripped]
                if stripped.lower().rstrip(".:") in ("references", "bibliography"):
                    in_references = True
                else:
                    in_references = False
                doc.spans.append(
                    Span(
                        span_id=new_id("span"),
                        text=stripped,
                        section=SectionType.HEADING,
                        location=SourceLocation(file_path=str(p), line=idx, char_start=char_offset),
                        heading_path=tuple(heading_path),
                        order_index=order,
                    )
                )
                order += 1
            elif not stripped:
                flush_paragraph()
            else:
                if in_references:
                    flush_paragraph()
                    doc.spans.append(
                        Span(
                            span_id=new_id("span"),
                            text=stripped,
                            section=SectionType.REFERENCE_LIST,
                            location=SourceLocation(file_path=str(p), line=idx, char_start=char_offset),
                            order_index=order,
                        )
                    )
                    doc.reference_entries_raw.append(stripped)
                    order += 1
                else:
                    paragraph_lines.append((stripped, idx, char_offset))
            char_offset += len(line) + 1

        flush_paragraph()

        if doc.spans and doc.title is None:
            first_heading = next((s for s in doc.spans if s.section == SectionType.HEADING), None)
            if first_heading is None and doc.spans:
                doc.title = doc.spans[0].text[:120]
            elif first_heading is not None:
                doc.title = first_heading.text

        return doc
