"""Generic "take any CorpusPlugin and put it in the index" driver, so every
source plugin shares the same chunking, fingerprinting, and document-
frequency bookkeeping.
"""
from __future__ import annotations

import re
from typing import Optional

from nermai.corpus.base import CorpusPlugin, ProgressCallback, ResumeState
from nermai.fingerprint.index import InvertedIndex
from nermai.fingerprint.winnow import ngram_set
from nermai.models import new_id
from nermai.normalize import tokenize

_PARA_SPLIT_RE = re.compile(r"\n\s*\n")


def _paragraphs(text: str, min_words: int = 8) -> list[str]:
    paras = [p.strip() for p in _PARA_SPLIT_RE.split(text) if p.strip()]
    if len(paras) <= 1:
        paras = [s.strip() for s in text.split("\n") if s.strip()]
    return [p for p in paras if len(p.split()) >= min_words]


def build_index_from_plugin(
    plugin: CorpusPlugin,
    index: InvertedIndex,
    resume_state: ResumeState,
    limit: int = 50,
    field_filter: Optional[str] = None,
    year_filter: Optional[str] = None,
    progress: Optional[ProgressCallback] = None,
    ngram_size: int = 5,
) -> dict:
    added, skipped = 0, 0
    doc_ngram_sets = []

    ok, reason = plugin.available()
    if not ok:
        if progress:
            progress(f"[{plugin.name}] unavailable: {reason}")
        return {"added": 0, "skipped": 0, "reason": reason}

    for doc in plugin.fetch(resume_state, limit=limit, field_filter=field_filter, year_filter=year_filter, progress=progress):
        if resume_state.is_done(doc.external_id):
            skipped += 1
            continue
        source_id = f"{plugin.collection}:{doc.external_id}"
        index.add_source(
            source_id, doc.title, plugin.collection, url=doc.url, doi=doc.doi,
            licence=plugin.licence_info().name, year=doc.year, field=doc.field,
        )
        spans = []
        all_tokens: list[str] = []
        for para in _paragraphs(doc.text):
            tokens = tokenize(para)
            if not tokens:
                continue
            all_tokens.extend(tokens)
            spans.append((new_id("span"), para, tokens, "body", {"file_path": doc.url or doc.external_id}))
        if spans:
            index.add_document(source_id, spans)
            doc_ngram_sets.append(ngram_set(all_tokens, ngram_size))
            added += 1
        resume_state.mark_done(doc.external_id)
        if progress:
            progress(f"[{plugin.name}] indexed {doc.title[:60]!r} ({added} so far)")

    if doc_ngram_sets:
        index.record_ngram_document_frequencies(doc_ngram_sets)

    return {"added": added, "skipped": skipped}
