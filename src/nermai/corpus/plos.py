"""PLOS Search API plugin: PLOS articles are CC BY 4.0, and the Search API
returns abstracts (and, for some articles, body text) with no API key
required. We index the abstract/snippet fields it returns; full-text body
indexing would need the PLOS allOfPLOS text corpus dump (noted below).
"""
from __future__ import annotations

import time
from typing import Iterator, Optional

import requests

from nermai.corpus.base import CorpusDocument, CorpusPlugin, LicenceInfo, ProgressCallback, ResumeState

SEARCH_URL = "https://api.plos.org/search"
USER_AGENT = "nermai-research-tool/0.1 (local, non-commercial research-integrity checker)"


class PLOSPlugin(CorpusPlugin):
    name = "plos"
    collection = "plos"

    def __init__(self, query: str = "subject:\"Computer and information sciences\"", polite_delay_s: float = 0.5):
        self.query = query
        self.polite_delay_s = polite_delay_s

    def licence_info(self) -> LicenceInfo:
        return LicenceInfo(
            name="CC BY 4.0 (PLOS)",
            url="https://plos.org/open-access/",
            redistribution_note=(
                "Attribution required. This plugin indexes abstracts via the public Search API; "
                "full-text indexing would use the separately-licensed allOfPLOS corpus dump."
            ),
        )

    def available(self) -> tuple[bool, str]:
        return True, ""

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
        rows = min(limit, 100)
        try:
            resp = session.get(
                SEARCH_URL,
                params={"q": self.query, "rows": rows, "fl": "id,title,abstract,publication_date"},
                timeout=20,
            )
            resp.raise_for_status()
            docs = resp.json().get("response", {}).get("docs", [])
        except requests.RequestException as exc:
            if progress:
                progress(f"[plos] network error: {exc}")
            return

        count = 0
        for d in docs:
            if count >= limit:
                break
            doi = d.get("id")
            if not doi or resume_state.is_done(doi):
                continue
            abstract = d.get("abstract")
            text = " ".join(abstract) if isinstance(abstract, list) else (abstract or "")
            if not text.strip():
                continue
            yield CorpusDocument(
                external_id=doi,
                title=" ".join(d.get("title", [])) if isinstance(d.get("title"), list) else (d.get("title") or doi),
                text=text,
                url=f"https://doi.org/{doi}",
                doi=doi,
                year=(d.get("publication_date") or "")[:4] or None,
                field="general science (PLOS)",
            )
            count += 1
            time.sleep(self.polite_delay_s)
