"""arXiv plugin via the public Atom API (export.arxiv.org/api/query).

This indexes titles + abstracts, which arXiv's API terms permit; indexing
*full text* at scale needs the arXiv bulk data on Requester-Pays S3/GCS
(https://info.arxiv.org/help/bulk_data.html), which is a separate,
much larger download this plugin does not attempt automatically - see
scripts/build_arxiv_subset.py for instructions on wiring that up.

Note: in some sandboxed/offline environments export.arxiv.org may be
network-unreachable; `available()` reports this clearly instead of silently
returning nothing.
"""
from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from typing import Iterator, Optional

import requests

from nermai.corpus.base import CorpusDocument, CorpusPlugin, LicenceInfo, ProgressCallback, ResumeState

API_URL = "https://export.arxiv.org/api/query"
USER_AGENT = "nermai-research-tool/0.1 (local, non-commercial research-integrity checker)"
ATOM_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

DEFAULT_CATEGORIES = ["cs.CV", "cs.CL", "cs.LG", "cs.NI", "eess.SP"]


class ArxivPlugin(CorpusPlugin):
    name = "arxiv"
    collection = "arxiv"

    def __init__(self, categories: list[str] | None = None, polite_delay_s: float = 3.0):
        self.categories = categories or DEFAULT_CATEGORIES
        self.polite_delay_s = polite_delay_s  # arXiv asks for >=3s between API requests

    def licence_info(self) -> LicenceInfo:
        return LicenceInfo(
            name="arXiv (per-article licence, often CC BY/CC BY-SA, some all-rights-reserved)",
            url="https://info.arxiv.org/help/license/index.html",
            redistribution_note=(
                "This plugin indexes title + abstract only, which arXiv's API terms permit. "
                "Full-text bulk indexing needs the separate arXiv bulk data agreement."
            ),
        )

    def available(self) -> tuple[bool, str]:
        try:
            requests.get(API_URL, params={"search_query": "all:test", "max_results": 1}, timeout=5)
            return True, ""
        except requests.RequestException as exc:
            return False, f"export.arxiv.org is not reachable from this machine right now ({exc})."

    def fetch(
        self,
        resume_state: ResumeState,
        limit: int = 50,
        field_filter: Optional[str] = None,
        year_filter: Optional[str] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> Iterator[CorpusDocument]:
        cats = [field_filter] if field_filter else self.categories
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
        count = 0
        for cat in cats:
            if count >= limit:
                break
            query = f"cat:{cat}"
            if year_filter:
                query += f" AND submittedDate:[{year_filter}01010000 TO {year_filter}12312359]"
            try:
                resp = session.get(
                    API_URL,
                    params={"search_query": query, "sortBy": "submittedDate", "sortOrder": "descending",
                            "max_results": min(limit - count, 50)},
                    timeout=20,
                )
                resp.raise_for_status()
                root = ET.fromstring(resp.text)
                for entry in root.findall("a:entry", ATOM_NS):
                    arxiv_id = entry.find("a:id", ATOM_NS).text.rsplit("/", 1)[-1]
                    if resume_state.is_done(arxiv_id):
                        continue
                    title = (entry.find("a:title", ATOM_NS).text or "").strip()
                    summary = (entry.find("a:summary", ATOM_NS).text or "").strip()
                    published = (entry.find("a:published", ATOM_NS).text or "")[:4]
                    yield CorpusDocument(
                        external_id=arxiv_id, title=title, text=summary,
                        url=f"https://arxiv.org/abs/{arxiv_id}", year=published or None, field=cat,
                    )
                    count += 1
                    if count >= limit:
                        break
            except requests.RequestException as exc:
                if progress:
                    progress(f"[arxiv] network error for category {cat}: {exc}")
            time.sleep(self.polite_delay_s)
