"""Corpus plugin interface. Every open-access source (arXiv, CORE, S2ORC,
PMC OA, PLOS, Wikipedia, the bundled demo corpus) implements this the same
way, so build_index() never has to special-case a source.

Each plugin documents its own licence terms (`licence_info`) because the
app is required to track and show attribution per source, not just blend
everything into one anonymous blob.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Optional

ProgressCallback = Callable[[str], None]


@dataclass
class LicenceInfo:
    name: str
    url: str
    redistribution_note: str
    attribution_required: bool = True


@dataclass
class CorpusDocument:
    external_id: str  # e.g. arXiv ID, DOI, PMCID, Wikipedia page ID
    title: str
    text: str  # full text if the licence allows local indexing (we still only ever display short snippets)
    url: Optional[str] = None
    doi: Optional[str] = None
    year: Optional[str] = None
    extra: dict = field(default_factory=dict)
    field: Optional[str] = None


class ResumeState:
    """Tiny JSON-backed "what have I already fetched" tracker, so a long
    download can be interrupted (Ctrl-C, network loss) and picked back up.
    """

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.done: set[str] = set()
        if self.path.exists():
            try:
                self.done = set(json.loads(self.path.read_text(encoding="utf-8")))
            except Exception:
                self.done = set()

    def mark_done(self, external_id: str) -> None:
        self.done.add(external_id)
        self.path.write_text(json.dumps(sorted(self.done)), encoding="utf-8")

    def is_done(self, external_id: str) -> bool:
        return external_id in self.done


class CorpusPlugin:
    name: str = "base"
    collection: str = "base"

    def licence_info(self) -> LicenceInfo:  # pragma: no cover - interface
        raise NotImplementedError

    def available(self) -> tuple[bool, str]:
        """Returns (is_usable_right_now, reason). E.g. False if an API key is missing."""
        return True, ""

    def fetch(
        self,
        resume_state: ResumeState,
        limit: int = 50,
        field_filter: Optional[str] = None,
        year_filter: Optional[str] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> Iterator[CorpusDocument]:  # pragma: no cover - interface
        raise NotImplementedError
