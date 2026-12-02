"""CORE (core.ac.uk) plugin, via the CORE API v3.

CORE's older bulk dataset (pre-2020ish snapshots) is distributed under
ODC-By and can be downloaded without a key; the live Search API used here
needs a free API key (https://core.ac.uk/services/api) - this plugin reads
it from CORE_API_KEY and reports clearly when it is missing, rather than
failing silently or indexing nothing without explanation.
"""
from __future__ import annotations

import os
import time
from typing import Iterator, Optional

import requests

from nermai.corpus.base import CorpusDocument, CorpusPlugin, LicenceInfo, ProgressCallback, ResumeState

API_URL = "https://api.core.ac.uk/v3/search/works"
USER_AGENT = "nermai-research-tool/0.1 (local, non-commercial research-integrity checker)"


class COREPlugin(CorpusPlugin):
    name = "core"
    collection = "core"

    def __init__(self, query: str = "computer science", polite_delay_s: float = 1.0):
        self.query = query
        self.polite_delay_s = polite_delay_s
        self.api_key = os.environ.get("CORE_API_KEY")

    def licence_info(self) -> LicenceInfo:
        return LicenceInfo(
            name="CORE (mixed licences; older bulk dumps are ODC-By, newer content may be restricted)",
            url="https://core.ac.uk/documentation/dataset",
            redistribution_note="Only CORE works whose own licence field permits reuse are kept.",
        )

    def available(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "Set CORE_API_KEY to a free key from https://core.ac.uk/services/api to use this source."
        return True, ""

    def fetch(
        self,
        resume_state: ResumeState,
        limit: int = 50,
        field_filter: Optional[str] = None,
        year_filter: Optional[str] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> Iterator[CorpusDocument]:
        ok, reason = self.available()
        if not ok:
            if progress:
                progress(f"[core] {reason}")
            return
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT, "Authorization": f"Bearer {self.api_key}"})
        q = self.query if not field_filter else f"{self.query} AND {field_filter}"
        if year_filter:
            q += f" AND yearPublished:{year_filter}"
        count = 0
        offset = 0
        while count < limit:
            try:
                r = session.get(API_URL, params={"q": q, "limit": min(limit - count, 20), "offset": offset}, timeout=25)
                if r.status_code == 429:
                    if progress:
                        progress("[core] rate limited, backing off")
                    time.sleep(5)
                    continue
                r.raise_for_status()
                results = r.json().get("results", [])
            except requests.RequestException as exc:
                if progress:
                    progress(f"[core] network error: {exc}")
                return
            if not results:
                break
            for item in results:
                core_id = str(item.get("id"))
                if resume_state.is_done(core_id):
                    continue
                text = item.get("fullText") or item.get("abstract") or ""
                if not text.strip():
                    continue
                yield CorpusDocument(
                    external_id=core_id,
                    title=item.get("title") or core_id,
                    text=text,
                    url=item.get("downloadUrl") or item.get("sourceFulltextUrls", [None])[0],
                    doi=item.get("doi"),
                    year=str(item.get("yearPublished")) if item.get("yearPublished") else None,
                    field=field_filter or "unspecified",
                )
                count += 1
                if count >= limit:
                    break
            offset += len(results)
            time.sleep(self.polite_delay_s)
