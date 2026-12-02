"""The lexical matching engine: ties together fingerprint candidate
retrieval, local alignment, boilerplate filtering, and citation-aware
classification into a single call that turns a parsed draft into a list of
MatchSpans. See semantic/match.py for the complementary paraphrase-finder
that runs on spans with no lexical match.
"""
from __future__ import annotations

from dataclasses import dataclass

from nermai.align import local_align
from nermai.boilerplate import BoilerplateFilter
from nermai.classify import classify_match
from nermai.config import DEFAULT_MATCHING_CONFIG, MatchingConfig
from nermai.fingerprint.index import InvertedIndex
from nermai.fingerprint.winnow import fingerprint_tokens
from nermai.models import (
    MatchMethod,
    MatchSpan,
    ParsedDocument,
    SectionType,
    SourceRef,
    Span,
    new_id,
)
from nermai.hidden.homoglyph import normalize_homoglyphs
from nermai.normalize import tokenize_with_offsets

EXCLUDED_FROM_MATCHING = {SectionType.EQUATION, SectionType.REFERENCE_LIST, SectionType.HEADING}


@dataclass
class MatchOptions:
    top_candidate_sources: int = 5
    top_candidate_spans_per_source: int = 2
    exclude_quotes_with_citation: bool = False  # if True, quoted+cited text is skipped entirely (not just classified)
    exclude_short_matches: bool = True


def eligible_spans(doc: ParsedDocument, exclude_quotes_with_citation: bool = False) -> list[Span]:
    out = []
    for s in doc.spans:
        if s.section in EXCLUDED_FROM_MATCHING:
            continue
        if exclude_quotes_with_citation and s.is_quoted and s.citation_markers:
            continue
        out.append(s)
    return out


def match_document(
    doc: ParsedDocument,
    index: InvertedIndex,
    boilerplate_filter: BoilerplateFilter | None = None,
    cfg: MatchingConfig | None = None,
    options: MatchOptions | None = None,
    exclude_source_ids: set[str] | None = None,
) -> list[MatchSpan]:
    cfg = cfg or DEFAULT_MATCHING_CONFIG
    options = options or MatchOptions()
    exclude_source_ids = exclude_source_ids or set()
    results: list[MatchSpan] = []

    for span in eligible_spans(doc, options.exclude_quotes_with_citation):
        # Homoglyphs are normalized before tokenizing (not before display) so a substitution
        # trick cannot hide a match; normalize_homoglyphs is 1:1 on character positions, so the
        # resulting offsets still slice correctly into the original span.text below.
        offsets = tokenize_with_offsets(normalize_homoglyphs(span.text))
        if len(offsets) < cfg.kgram_size:
            continue
        draft_tokens = [t for t, _, _ in offsets]

        fps = fingerprint_tokens(draft_tokens, cfg.kgram_size, cfg.winnow_window)
        if not fps:
            continue
        hashes = [h for _, h in fps]
        hits = index.lookup_hashes(hashes)

        candidate_counts: dict[tuple[str, str], int] = {}
        for matches_for_hash in hits.values():
            for source_id, span_id, _pos in matches_for_hash:
                if source_id in exclude_source_ids:
                    continue
                candidate_counts[(source_id, span_id)] = candidate_counts.get((source_id, span_id), 0) + 1

        # keep the strongest few candidate spans per source, then the strongest few sources overall
        by_source: dict[str, list[tuple[str, int]]] = {}
        for (source_id, span_id), count in candidate_counts.items():
            by_source.setdefault(source_id, []).append((span_id, count))

        ranked_sources = sorted(by_source.items(), key=lambda kv: -sum(c for _, c in kv[1]))
        ranked_sources = ranked_sources[: options.top_candidate_sources]

        for source_id, span_hits in ranked_sources:
            source_meta = index.get_source(source_id)
            if not source_meta:
                continue
            span_hits.sort(key=lambda sc: -sc[1])
            for span_id, _count in span_hits[: options.top_candidate_spans_per_source]:
                record = index.get_span(span_id)
                if not record:
                    continue
                cand_offsets = tokenize_with_offsets(normalize_homoglyphs(record.snippet))
                cand_tokens = [t for t, _, _ in cand_offsets]
                if len(cand_tokens) < cfg.kgram_size:
                    continue

                alignments = local_align(draft_tokens, cand_tokens)
                for aln in alignments:
                    if options.exclude_short_matches and aln.aligned_length < cfg.small_match_exclusion_tokens:
                        continue

                    a_start_char = offsets[aln.a_start][1]
                    a_end_char = offsets[min(aln.a_end, len(offsets) - 1)][2]
                    matched_draft_text = span.text[a_start_char:a_end_char]
                    b_start_char = cand_offsets[aln.b_start][1] if aln.b_start < len(cand_offsets) else 0
                    b_end_char = cand_offsets[min(aln.b_end, len(cand_offsets) - 1)][2]
                    matched_source_text = record.snippet[b_start_char:b_end_char]

                    boilerplate = (
                        boilerplate_filter.evaluate(draft_tokens[aln.a_start : aln.a_end], matched_draft_text)
                        if boilerplate_filter
                        else None
                    )

                    match_type, confidence, rationale = classify_match(
                        span, aln.similarity, MatchMethod.LEXICAL_ALIGNMENT, source_meta["collection"], boilerplate
                    )

                    source_ref = SourceRef(
                        source_id=source_id,
                        title=source_meta["title"] or "(untitled source)",
                        collection=source_meta["collection"],
                        url=source_meta.get("url"),
                        doi=source_meta.get("doi"),
                        licence=source_meta.get("licence"),
                    )

                    results.append(
                        MatchSpan(
                            match_id=new_id("match"),
                            draft_span_ids=[span.span_id],
                            draft_text=matched_draft_text,
                            draft_location=span.location,
                            source=source_ref,
                            source_text=matched_source_text,
                            method=MatchMethod.LEXICAL_ALIGNMENT,
                            similarity=aln.similarity,
                            match_type=match_type,
                            token_count=aln.aligned_length,
                            confidence=confidence,
                            rationale=rationale,
                        )
                    )

    return results
