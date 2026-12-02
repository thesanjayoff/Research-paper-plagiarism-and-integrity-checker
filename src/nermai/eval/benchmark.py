"""Runs the synthetic obfuscation-level benchmark and the false-positive
check against a given local index, using whatever source documents are
already indexed (by default, the bundled demo corpus - small by design, so
this runs in seconds; point it at a bigger built index to get a benchmark
closer to the spec's "200 open-access papers" scale).
"""
from __future__ import annotations

import statistics
import tempfile
from dataclasses import dataclass
from pathlib import Path

from nermai.boilerplate import BoilerplateFilter
from nermai.eval.metrics import DetectionMetrics, evaluate_spans
from nermai.eval.synthetic import OBFUSCATION_LEVELS, build_synthetic_draft
from nermai.fingerprint.index import InvertedIndex
from nermai.match import match_document
from nermai.models import MatchType
from nermai.parsing.plaintext import PlainTextParser
from nermai.semantic.embed import Embedder
from nermai.semantic.match import semantic_match_document


def _match_char_ranges(doc, matches) -> list[tuple[int, int]]:
    span_by_id = {s.span_id: s for s in doc.spans}
    ranges = []
    for m in matches:
        span = span_by_id.get(m.draft_span_ids[0]) if m.draft_span_ids else None
        if span is None or span.location.char_start is None:
            continue
        offset = span.text.find(m.draft_text)
        if offset == -1:
            continue
        start = span.location.char_start + offset
        ranges.append((start, start + len(m.draft_text)))
    return ranges


def _run_pipeline_on_text(text: str, index: InvertedIndex, boilerplate: BoilerplateFilter, embedder):
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False, encoding="utf-8") as tmp:
        tmp.write(text)
        tmp_path = Path(tmp.name)
    try:
        doc = PlainTextParser().parse(str(tmp_path))
        matches = match_document(doc, index, boilerplate_filter=boilerplate)
        if embedder is not None:
            matched_ids = {sid for m in matches for sid in m.draft_span_ids}
            matches += semantic_match_document(doc, index, embedder, matched_ids)
        return doc, matches
    finally:
        tmp_path.unlink(missing_ok=True)


def _average_metrics(metrics_list: list[DetectionMetrics]) -> DetectionMetrics:
    if not metrics_list:
        return DetectionMetrics(0, 0, 0, 1, 0, 0, 0, 0)
    fields = ["precision", "recall", "f1", "granularity", "plagdet"]
    avg = {f: statistics.mean(getattr(m, f) for m in metrics_list) for f in fields}
    return DetectionMetrics(
        **avg,
        num_ground_truth=sum(m.num_ground_truth for m in metrics_list),
        num_detections=sum(m.num_detections for m in metrics_list),
        num_detected_cases=sum(m.num_detected_cases for m in metrics_list),
    )


def run_synthetic_benchmark(
    index: InvertedIndex,
    source_pool: list[tuple[str, str]],
    levels: list[str] | None = None,
    drafts_per_level: int = 3,
    use_semantic: bool = True,
) -> dict[str, DetectionMetrics]:
    levels = levels or OBFUSCATION_LEVELS
    boilerplate = BoilerplateFilter(index, total_indexed_docs=max(index.stats()["sources"], 1))
    embedder = Embedder() if use_semantic else None

    results: dict[str, DetectionMetrics] = {}
    for level in levels:
        per_draft_metrics = []
        for i in range(drafts_per_level):
            draft = build_synthetic_draft(f"{level}_{i}", source_pool, levels=[level], seed=i * 17 + hash(level) % 1000)
            doc, matches = _run_pipeline_on_text(draft.text, index, boilerplate, embedder)
            detections = _match_char_ranges(doc, matches)
            ground_truth = [(gt.draft_char_start, gt.draft_char_end) for gt in draft.ground_truth]
            per_draft_metrics.append(evaluate_spans(ground_truth, detections))
        results[level] = _average_metrics(per_draft_metrics)
    return results


@dataclass
class FalsePositiveResult:
    document_label: str
    word_count: int
    flagged_words: int
    flagged_ratio: float
    match_count: int


def run_false_positive_check(
    index: InvertedIndex,
    honest_documents: list[tuple[str, str]],  # (label, text)
    use_semantic: bool = True,
) -> list[FalsePositiveResult]:
    boilerplate = BoilerplateFilter(index, total_indexed_docs=max(index.stats()["sources"], 1))
    embedder = Embedder() if use_semantic else None
    results = []
    for label, text in honest_documents:
        doc, matches = _run_pipeline_on_text(text, index, boilerplate, embedder)
        non_common = [m for m in matches if m.match_type != MatchType.COMMON_PHRASE]
        flagged_words = sum(m.token_count for m in non_common)
        word_count = max(len(text.split()), 1)
        results.append(FalsePositiveResult(
            document_label=label, word_count=word_count, flagged_words=flagged_words,
            flagged_ratio=min(flagged_words / word_count, 1.0), match_count=len(non_common),
        ))
    return results
