"""Wikipedia plugin: fetches full plain-text article content via the public
MediaWiki API for a curated list of CS/EE-relevant articles. Real network
calls, no API key required - good for building a genuinely working demo
index without any bulk dump download.

Licence: CC BY-SA 4.0. We keep only the articles explicitly requested, and
show short snippets with a link back to the source article, never the
full article text, in the UI (see report/export.py).
"""
from __future__ import annotations

import time
from typing import Iterator, Optional

import requests

from nermai.corpus.base import CorpusDocument, CorpusPlugin, LicenceInfo, ProgressCallback, ResumeState

API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "nermai-research-tool/0.1 (local, non-commercial research-integrity checker; no contact URL configured)"

DEFAULT_ARTICLES = [
    "Machine learning", "Deep learning", "Convolutional neural network",
    "Recurrent neural network", "Natural language processing",
    "Computer vision", "Reinforcement learning", "Support vector machine",
    "Artificial neural network", "Transformer (deep learning architecture)",
    "Wireless sensor network", "Internet of things", "Cloud computing",
    "Cryptographic hash function", "Public-key cryptography",
    "Software-defined networking", "Edge computing", "Distributed computing",
    "Blockchain", "Quantum computing",
]


class WikipediaPlugin(CorpusPlugin):
    name = "wikipedia"
    collection = "wikipedia"

    def __init__(self, articles: list[str] | None = None, polite_delay_s: float = 0.3):
        self.articles = articles or DEFAULT_ARTICLES
        self.polite_delay_s = polite_delay_s

    def licence_info(self) -> LicenceInfo:
        return LicenceInfo(
            name="CC BY-SA 4.0 (Wikipedia)",
            url="https://en.wikipedia.org/wiki/Wikipedia:Reusing_Wikipedia_content",
            redistribution_note="Share-alike attribution required; we store only short snippets + a link.",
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
        count = 0
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
        for title in self.articles:
            if count >= limit:
                break
            if resume_state.is_done(title):
                continue
            try:
                resp = session.get(
                    API_URL,
                    params={
                        "action": "query", "prop": "extracts", "explaintext": 1,
                        "exsectionformat": "plain", "format": "json", "titles": title,
                    },
                    timeout=15,
                )
                resp.raise_for_status()
                pages = resp.json().get("query", {}).get("pages", {})
                page = next(iter(pages.values()), None)
                if not page or "extract" not in page or not page["extract"].strip():
                    if progress:
                        progress(f"[wikipedia] skipped {title!r} (no extract)")
                    continue
                yield CorpusDocument(
                    external_id=title,
                    title=title,
                    text=page["extract"],
                    url=f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}",
                    field="general",
                )
                count += 1
            except requests.RequestException as exc:
                if progress:
                    progress(f"[wikipedia] network error for {title!r}: {exc}")
                continue
            finally:
                time.sleep(self.polite_delay_s)
