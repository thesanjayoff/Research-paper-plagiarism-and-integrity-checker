"""Semantic Scholar S2ORC, via the Datasets API.

S2ORC snapshots are multi-gigabyte bulk releases (not a simple per-query
search), gated behind a free API key
(https://www.semanticscholar.org/product/api). This plugin lists the
current release and streams a small number of records from one shard as a
laptop-scale sample, rather than ever auto-downloading a full release.
Set S2_API_KEY to use it.
"""
from __future__ import annotations

import os
from typing import Iterator, Optional

import requests

from nermai.corpus.base import CorpusDocument, CorpusPlugin, LicenceInfo, ProgressCallback, ResumeState

DATASETS_API = "https://api.semanticscholar.org/datasets/v1"
USER_AGENT = "nermai-research-tool/0.1 (local, non-commercial research-integrity checker)"


class S2ORCPlugin(CorpusPlugin):
    name = "s2orc"
    collection = "s2orc"

    def __init__(self):
        self.api_key = os.environ.get("S2_API_KEY")

    def licence_info(self) -> LicenceInfo:
        return LicenceInfo(
            name="S2ORC (Semantic Scholar Open Research Corpus; mixed per-paper licences)",
            url="https://github.com/allenai/s2orc",
            redistribution_note="Only papers S2ORC marks as open-access full text are indexed.",
        )

    def available(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "Set S2_API_KEY to a free key from https://www.semanticscholar.org/product/api to use this source."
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
                progress(f"[s2orc] {reason}")
            return
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT, "x-api-key": self.api_key})
        try:
            releases = session.get(f"{DATASETS_API}/release/", timeout=20).json()
            latest = releases[-1]
            manifest = session.get(f"{DATASETS_API}/release/{latest}/dataset/s2orc", timeout=20).json()
            shard_urls = manifest.get("files", [])[:1]  # one shard only - this is a sample, not a bulk build
        except (requests.RequestException, KeyError, IndexError) as exc:
            if progress:
                progress(f"[s2orc] could not list dataset release/shards: {exc}")
            return

        if progress:
            progress(
                f"[s2orc] NOTE: streaming at most {limit} records from one shard of release {latest} as a sample. "
                "A real corpus build needs a dedicated bulk-download job against the full shard list."
            )
        count = 0
        for shard_url in shard_urls:
            if count >= limit:
                break
            try:
                with session.get(shard_url, stream=True, timeout=60) as resp:
                    resp.raise_for_status()
                    import gzip
                    import json as _json

                    with gzip.GzipFile(fileobj=resp.raw) as gz:
                        for line in gz:
                            if count >= limit:
                                break
                            try:
                                rec = _json.loads(line)
                            except _json.JSONDecodeError:
                                continue
                            paper_id = str(rec.get("corpusid") or rec.get("paper_id"))
                            if resume_state.is_done(paper_id):
                                continue
                            content = rec.get("content", {})
                            text = content.get("text") or content.get("abstract") or ""
                            if not text.strip():
                                continue
                            yield CorpusDocument(
                                external_id=paper_id,
                                title=rec.get("title") or paper_id,
                                text=text,
                                url=rec.get("openaccessinfo", {}).get("externalids", {}).get("url"),
                                field=field_filter or "unspecified",
                            )
                            count += 1
            except requests.RequestException as exc:
                if progress:
                    progress(f"[s2orc] shard download failed: {exc}")
