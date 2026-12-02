"""Semantic (paraphrase) matching: for draft spans with no lexical match,
retrieve a small candidate pool via the cheap SimHash doc-level sketch
(so we never have to embed the whole corpus), embed just that pool, rank
by cosine similarity, and apply a lightweight "verification" step (shared
content-word overlap) in place of a full cross-encoder/NLI model. Reported
as "possible paraphrase" with lower confidence than a lexical match.
"""
from __future__ import annotations

import numpy as np

from nermai.classify import classify_match
from nermai.config import DEFAULT_MATCHING_CONFIG, MatchingConfig
from nermai.hidden.homoglyph import normalize_homoglyphs
from nermai.match import EXCLUDED_FROM_MATCHING
from nermai.models import MatchMethod, MatchSpan, ParsedDocument, SourceRef, new_id
from nermai.normalize import STOPWORDS, tokenize
from nermai.semantic.embed import Embedder

MIN_CONTENT_WORD_OVERLAP = 0.15


def _content_words(tokens: list[str]) -> set[str]:
    return {t.lower() for t in tokens if t.lower() not in STOPWORDS and len(t) > 2}


def _verify_overlap(a_tokens: list[str], b_tokens: list[str]) -> float:
    a, b = _content_words(a_tokens), _content_words(b_tokens)
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def semantic_match_document(
    doc: ParsedDocument,
    index,
    embedder: Embedder,
    already_matched_span_ids: set[str],
    cfg: MatchingConfig | None = None,
    candidate_sources_per_span: int = 10,
    candidate_spans_cap: int = 150,
) -> list[MatchSpan]:
    cfg = cfg or DEFAULT_MATCHING_CONFIG
    results: list[MatchSpan] = []

    for span in doc.spans:
        if span.section in EXCLUDED_FROM_MATCHING or span.span_id in already_matched_span_ids:
            continue
        draft_tokens = tokenize(normalize_homoglyphs(span.text))
        if len(draft_tokens) < cfg.small_match_exclusion_tokens:
            continue

        candidate_sources = index.candidate_sources_by_sketch(draft_tokens, top_n=candidate_sources_per_span)
        if not candidate_sources:
            continue

        candidate_records = []
        for source_id, _sim in candidate_sources:
            for rec in index.spans_for_source(source_id):
                candidate_records.append(rec)
                if len(candidate_records) >= candidate_spans_cap:
                    break
            if len(candidate_records) >= candidate_spans_cap:
                break
        if not candidate_records:
            continue

        texts = [span.text] + [r.snippet for r in candidate_records]
        embeddings = embedder.encode(texts)
        if embeddings.shape[0] < 2:
            continue
        draft_vec = embeddings[0]
        cand_vecs = embeddings[1:]

        norms = np.linalg.norm(cand_vecs, axis=1) * (np.linalg.norm(draft_vec) or 1e-9)
        norms[norms == 0] = 1e-9
        sims = (cand_vecs @ draft_vec) / norms

        best_idx = int(np.argmax(sims))
        best_sim = float(sims[best_idx])
        # The bag-of-words fallback produces systematically lower cosine scores than a trained
        # sentence encoder even for genuine paraphrases, so its effective bar is relaxed - the
        # resulting match is still always reported with reduced confidence (see below).
        effective_threshold = cfg.semantic_similarity_threshold if embedder.is_full_quality else cfg.semantic_similarity_threshold * 0.6
        if best_sim < effective_threshold:
            continue

        record = candidate_records[best_idx]
        overlap = _verify_overlap(draft_tokens, tokenize(record.snippet))
        if overlap < MIN_CONTENT_WORD_OVERLAP:
            continue  # fails the lightweight verification step - likely just topical similarity

        source_meta = index.get_source(record.source_id)
        if not source_meta:
            continue

        confidence = min(best_sim, 0.75)
        if not embedder.is_full_quality:
            confidence *= 0.7

        match_type, _conf, rationale = classify_match(
            span, best_sim, MatchMethod.SEMANTIC, source_meta["collection"], boilerplate=None
        )
        backend_note = (
            "" if embedder.is_full_quality else
            " (using the lightweight bag-of-words fallback embedder, not a full sentence encoder - treat this as a weaker signal.)"
        )

        results.append(MatchSpan(
            match_id=new_id("match"),
            draft_span_ids=[span.span_id],
            draft_text=span.text,
            draft_location=span.location,
            source=SourceRef(
                source_id=record.source_id, title=source_meta["title"] or "(untitled source)",
                collection=source_meta["collection"], url=source_meta.get("url"), doi=source_meta.get("doi"),
                licence=source_meta.get("licence"),
            ),
            source_text=record.snippet,
            method=MatchMethod.SEMANTIC,
            similarity=best_sim,
            match_type=match_type,
            token_count=len(draft_tokens),
            confidence=confidence,
            rationale=rationale + backend_note,
        ))

    return results
