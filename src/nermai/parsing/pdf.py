from __future__ import annotations

from nermai.models import ParsedDocument
from nermai.parsing import grobid_client
from nermai.parsing.base import Parser
from nermai.parsing.pdf_fallback import PDFFallbackParser


class PDFParser(Parser):
    """Tries GROBID first (better structure/refs); falls back to PyMuPDF."""

    def parse(self, path: str, password: str | None = None, ocr: bool = False) -> ParsedDocument:
        if grobid_client.is_available():
            try:
                tei = grobid_client.process_fulltext(path)
                doc = grobid_client.parse_tei(tei, path)
                if doc.spans:
                    return doc
            except Exception:
                pass  # fall through to the local fallback parser
        return PDFFallbackParser().parse(path, password=password, ocr=ocr)
