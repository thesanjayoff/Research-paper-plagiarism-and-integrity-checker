"""PubMed Central Open Access subset, via NCBI E-utilities (esearch +
efetch), no API key required for this volume of use. Parses the JATS XML
that efetch returns for title, abstract, and body paragraphs.

Per-article licence varies within the PMC OA subset (CC BY, CC BY-NC, CC0,
etc.) - we read the <license> element per article and record it, rather
than assuming one blanket licence for the whole source.
"""
from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from typing import Iterator, Optional

import requests

from nermai.corpus.base import CorpusDocument, CorpusPlugin, LicenceInfo, ProgressCallback, ResumeState

ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
USER_AGENT = "nermai-research-tool/0.1 (local, non-commercial research-integrity checker)"


def _text_of(el) -> str:
    return "".join(el.itertext()).strip() if el is not None else ""


class PMCPlugin(CorpusPlugin):
    name = "pmc_oa"
    collection = "pmc_oa"

    def __init__(self, term: str = "(computer science OR electrical engineering) AND open access[filter]", polite_delay_s: float = 0.4):
        self.term = term
        self.polite_delay_s = polite_delay_s

    def licence_info(self) -> LicenceInfo:
        return LicenceInfo(
            name="PMC Open Access subset (per-article licence, usually CC BY / CC BY-NC / CC0)",
            url="https://www.ncbi.nlm.nih.gov/pmc/tools/openftlist/",
            redistribution_note="Per-article licence is read from the JATS XML and stored with each source.",
        )

    def available(self) -> tuple[bool, str]:
        try:
            requests.get(ESEARCH_URL, timeout=5)
            return True, ""
        except requests.RequestException as exc:
            return False, f"NCBI E-utilities not reachable right now ({exc})."

    def fetch(
        self,
        resume_state: ResumeState,
        limit: int = 50,
        field_filter: Optional[str] = None,
        year_filter: Optional[str] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> Iterator[CorpusDocument]:
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
        term = self.term if not field_filter else f"({field_filter}) AND open access[filter]"
        try:
            r = session.get(ESEARCH_URL, params={"db": "pmc", "term": term, "retmax": limit, "retmode": "json"}, timeout=20)
            r.raise_for_status()
            ids = r.json().get("esearchresult", {}).get("idlist", [])
        except requests.RequestException as exc:
            if progress:
                progress(f"[pmc_oa] esearch failed: {exc}")
            return

        count = 0
        for pmcid in ids:
            if count >= limit:
                break
            if resume_state.is_done(pmcid):
                continue
            try:
                r = session.get(
                    EFETCH_URL, params={"db": "pmc", "id": pmcid, "rettype": "full", "retmode": "xml"}, timeout=25
                )
                r.raise_for_status()
                root = ET.fromstring(r.text)
                article = root.find(".//article")
                if article is None:
                    continue
                title = _text_of(article.find(".//article-title"))
                abstract = _text_of(article.find(".//abstract"))
                body_paras = [_text_of(p) for p in article.findall(".//body//p")]
                text = "\n\n".join([abstract] + body_paras) if (abstract or body_paras) else ""
                if not text.strip():
                    continue
                licence_el = article.find(".//permissions/license")
                licence_type = licence_el.get("license-type") if licence_el is not None else None
                doi_el = article.find(".//article-id[@pub-id-type='doi']")
                yield CorpusDocument(
                    external_id=pmcid,
                    title=title or f"PMC{pmcid}",
                    text=text,
                    url=f"https://www.ncbi.nlm.nih.gov/pmc/articles/PMC{pmcid}/",
                    doi=_text_of(doi_el) or None,
                    field="pmc_oa",
                    extra={"licence_type": licence_type or "unknown"},
                )
                count += 1
            except (requests.RequestException, ET.ParseError) as exc:
                if progress:
                    progress(f"[pmc_oa] skipped {pmcid}: {exc}")
            time.sleep(self.polite_delay_s)
