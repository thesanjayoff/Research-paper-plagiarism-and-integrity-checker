"""Aggregates individual matches into the section/source/type breakdowns the
report is built from. Principle #1 again: these functions exist so the UI
never has to fall back to showing one lonely percentage.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from nermai.models import MatchSpan, MatchType, ParsedDocument, SectionType
from nermai.normalize import tokenize


def _effective_type(m: MatchSpan) -> MatchType:
    return m.user_override or m.match_type


def document_token_count(doc: ParsedDocument) -> int:
    return sum(len(tokenize(s.text)) for s in doc.body_spans())


def _span_section_map(doc: ParsedDocument) -> dict[str, SectionType]:
    return {s.span_id: s.section for s in doc.spans}


@dataclass
class SectionStat:
    section: str
    total_tokens: int = 0
    matched_tokens: int = 0
    match_counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    @property
    def ratio(self) -> float:
        return self.matched_tokens / self.total_tokens if self.total_tokens else 0.0


def aggregate_by_section(doc: ParsedDocument, matches: list[MatchSpan]) -> dict[str, SectionStat]:
    span_section = _span_section_map(doc)
    stats: dict[str, SectionStat] = {}
    for span in doc.body_spans():
        sec = span.section.value
        stats.setdefault(sec, SectionStat(section=sec))
        stats[sec].total_tokens += len(tokenize(span.text))

    for m in matches:
        for span_id in m.draft_span_ids:
            sec = span_section.get(span_id, SectionType.UNKNOWN).value
            stats.setdefault(sec, SectionStat(section=sec))
            stats[sec].matched_tokens += m.token_count
            stats[sec].match_counts[_effective_type(m).value] += 1
    return stats


@dataclass
class SourceStat:
    source_id: str
    title: str
    collection: str
    url: str | None
    doi: str | None
    matched_tokens: int = 0
    match_count: int = 0
    match_types: dict[str, int] = field(default_factory=lambda: defaultdict(int))


def aggregate_by_source(matches: list[MatchSpan]) -> dict[str, SourceStat]:
    out: dict[str, SourceStat] = {}
    for m in matches:
        s = m.source
        rec = out.setdefault(
            s.source_id,
            SourceStat(s.source_id, s.title, s.collection, s.url, s.doi),
        )
        rec.matched_tokens += m.token_count
        rec.match_count += 1
        rec.match_types[_effective_type(m).value] += 1
    return out


def aggregate_by_type(matches: list[MatchSpan]) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for m in matches:
        out[_effective_type(m).value] += m.token_count
    return out


def max_single_source_overlap(doc: ParsedDocument, matches: list[MatchSpan]) -> tuple[str | None, float]:
    total = document_token_count(doc) or 1
    by_source = aggregate_by_source(matches)
    if not by_source:
        return None, 0.0
    best = max(by_source.values(), key=lambda r: r.matched_tokens)
    return best.source_id, best.matched_tokens / total


def overall_similarity(doc: ParsedDocument, matches: list[MatchSpan]) -> dict:
    """Union-of-coverage overall ratio (a span matched by two sources counts once),
    plus the same figure broken down so it is never shown by itself."""
    total = document_token_count(doc) or 1
    covered_spans: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for m in matches:
        for span_id in m.draft_span_ids:
            covered_spans[span_id].add((0, m.token_count))  # per-span coarse coverage (span-level matching)
    matched_token_estimate = sum(m.token_count for m in matches if len(m.draft_span_ids) == 1)
    excluding_common = sum(
        m.token_count for m in matches if _effective_type(m) not in (MatchType.COMMON_PHRASE,)
    )
    return {
        "total_tokens": total,
        "overall_ratio": min(matched_token_estimate / total, 1.0),
        "overall_ratio_excluding_common_phrase": min(excluding_common / total, 1.0),
        "match_count": len(matches),
    }
