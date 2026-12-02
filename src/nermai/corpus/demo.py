"""The bundled demo corpus: a handful of short, original (CC0) CS/EE texts
shipped in data/demo_corpus/, so Nermai has something real to check against
offline, on first run, with zero downloads. Not a substitute for a real
open-access index - every report built against it says so explicitly.
"""
from __future__ import annotations

import json
from typing import Iterator, Optional

from nermai.config import DEMO_CORPUS_DIR
from nermai.corpus.base import CorpusDocument, CorpusPlugin, LicenceInfo, ProgressCallback, ResumeState


class DemoCorpusPlugin(CorpusPlugin):
    name = "demo_corpus"
    collection = "demo_corpus"

    def __init__(self, corpus_dir=None):
        self.corpus_dir = corpus_dir or DEMO_CORPUS_DIR

    def licence_info(self) -> LicenceInfo:
        return LicenceInfo(
            name="CC0-1.0 (written for this project)",
            url="https://creativecommons.org/publicdomain/zero/1.0/",
            redistribution_note="Public domain; safe to index and display in full if ever needed.",
        )

    def available(self) -> tuple[bool, str]:
        manifest = self.corpus_dir / "manifest.json"
        if not manifest.exists():
            return False, f"No manifest.json found in {self.corpus_dir}"
        return True, ""

    def fetch(
        self,
        resume_state: ResumeState,
        limit: int = 50,
        field_filter: Optional[str] = None,
        year_filter: Optional[str] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> Iterator[CorpusDocument]:
        manifest = json.loads((self.corpus_dir / "manifest.json").read_text(encoding="utf-8"))
        count = 0
        for entry in manifest["documents"]:
            if count >= limit:
                break
            if field_filter and entry.get("field") != field_filter:
                continue
            if year_filter and entry.get("year") != year_filter:
                continue
            if resume_state.is_done(entry["id"]):
                continue
            text_path = self.corpus_dir / entry["file"]
            if not text_path.exists():
                if progress:
                    progress(f"[demo_corpus] missing file: {entry['file']}")
                continue
            yield CorpusDocument(
                external_id=entry["id"],
                title=entry["title"],
                text=text_path.read_text(encoding="utf-8"),
                url=str(text_path),
                year=entry.get("year"),
                field=entry.get("field"),
            )
            count += 1
