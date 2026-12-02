"""Thin client for an optional, locally-run GROBID instance.

GROBID gives much better structure/reference extraction than our PyMuPDF
fallback, but it is a separate Java service we do not bundle. If it is not
reachable, PDFParser silently falls back to pdf_fallback.py.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import requests

from nermai.config import GROBID_URL
from nermai.models import ParsedDocument, ParserKind, SectionType, SourceLocation, Span, new_id
from nermai.parsing.base import extract_citation_markers

TEI_NS = {"tei": "http://www.tei-c.org/ns/1.0"}


def is_available(timeout: float = 1.5) -> bool:
    try:
        r = requests.get(f"{GROBID_URL}/api/isalive", timeout=timeout)
        return r.status_code == 200
    except requests.RequestException:
        return False


def process_fulltext(path: str, timeout: float = 120.0) -> str:
    with open(path, "rb") as fh:
        files = {"input": fh}
        data = {"consolidateCitations": "0", "includeRawCitations": "1"}
        r = requests.post(f"{GROBID_URL}/api/processFulltextDocument", files=files, data=data, timeout=timeout)
    r.raise_for_status()
    return r.text


def _text_of(el) -> str:
    return "".join(el.itertext()).strip()


def parse_tei(tei_xml: str, source_path: str) -> ParsedDocument:
    root = ET.fromstring(tei_xml)
    doc = ParsedDocument(doc_id=new_id("doc"), source_path=source_path, parser=ParserKind.PDF_GROBID)
    order = 0

    title_el = root.find(".//tei:titleStmt/tei:title", TEI_NS)
    if title_el is not None:
        doc.title = _text_of(title_el)
        doc.spans.append(Span(new_id("span"), doc.title, SectionType.TITLE, SourceLocation(source_path), order_index=order))
        order += 1

    abstract_el = root.find(".//tei:profileDesc/tei:abstract", TEI_NS)
    if abstract_el is not None:
        text = _text_of(abstract_el)
        if text:
            doc.spans.append(Span(new_id("span"), text, SectionType.ABSTRACT, SourceLocation(source_path), order_index=order))
            order += 1

    heading_path: list[str] = []
    body = root.find(".//tei:text/tei:body", TEI_NS)
    if body is not None:
        for div in body.findall(".//tei:div", TEI_NS):
            head = div.find("tei:head", TEI_NS)
            if head is not None:
                title = _text_of(head)
                heading_path = [title]
                doc.spans.append(Span(new_id("span"), title, SectionType.HEADING, SourceLocation(source_path), order_index=order))
                order += 1
            is_ack = bool(heading_path) and "acknowledg" in heading_path[-1].lower()
            for p in div.findall("tei:p", TEI_NS):
                text = _text_of(p)
                if not text:
                    continue
                section = SectionType.ACKNOWLEDGMENT if is_ack else SectionType.BODY
                doc.spans.append(
                    Span(
                        new_id("span"), text, section, SourceLocation(source_path),
                        citation_markers=extract_citation_markers(text),
                        heading_path=tuple(heading_path), order_index=order,
                    )
                )
                order += 1

    for fig in root.findall(".//tei:figure", TEI_NS):
        head = fig.find("tei:head", TEI_NS)
        figDesc = fig.find("tei:figDesc", TEI_NS)
        cap_text = _text_of(head) if head is not None else (_text_of(figDesc) if figDesc is not None else "")
        if cap_text:
            doc.spans.append(Span(new_id("span"), cap_text, SectionType.CAPTION, SourceLocation(source_path), order_index=order))
            order += 1

    for bibl in root.findall(".//tei:listBibl/tei:biblStruct", TEI_NS):
        raw = _text_of(bibl)
        if raw:
            doc.spans.append(Span(new_id("span"), raw, SectionType.REFERENCE_LIST, SourceLocation(source_path), order_index=order))
            doc.reference_entries_raw.append(raw)
            order += 1

    if doc.title is None and doc.spans:
        doc.title = doc.spans[0].text[:120]
    return doc
