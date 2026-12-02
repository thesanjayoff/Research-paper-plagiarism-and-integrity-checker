"""Detection-quality metrics, following the PAN plagiarism-detection shared
tasks' character-span framework (Potthast et al.): precision, recall,
granularity, and the combined "plagdet" score - reimplemented here from
the published definitions, not copied from any PAN toolkit.

  recall    = (1/|S|) * sum_{s in S} |union(overlaps(s, R))| / |s|
  precision = (1/|R|) * sum_{r in R} |union(overlaps(r, S))| / |r|
  granularity = (1/|S|) * sum_{s in S} |{r in R : overlaps(r, s)}|   (1.0 is ideal)
  plagdet   = F1 / log2(1 + granularity),  F1 = 2PR/(P+R)

S = ground-truth character ranges, R = detected character ranges, both in
the same draft's character coordinates.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


Span = tuple[int, int]  # (start, end), end-exclusive


def _overlap_len(a: Span, b: Span) -> int:
    return max(0, min(a[1], b[1]) - max(a[0], b[0]))


def _union_len(spans: list[Span]) -> int:
    if not spans:
        return 0
    spans = sorted(spans)
    total = 0
    cur_start, cur_end = spans[0]
    for s, e in spans[1:]:
        if s > cur_end:
            total += cur_end - cur_start
            cur_start, cur_end = s, e
        else:
            cur_end = max(cur_end, e)
    total += cur_end - cur_start
    return total


@dataclass
class DetectionMetrics:
    precision: float
    recall: float
    f1: float
    granularity: float
    plagdet: float
    num_ground_truth: int
    num_detections: int
    num_detected_cases: int  # ground-truth cases with at least one overlapping detection


def evaluate_spans(ground_truth: list[Span], detections: list[Span]) -> DetectionMetrics:
    S, R = ground_truth, detections

    if not S and not R:
        return DetectionMetrics(1.0, 1.0, 1.0, 1.0, 1.0, 0, 0, 0)
    if not S:
        return DetectionMetrics(0.0, 1.0, 0.0, 1.0, 0.0, 0, len(R), 0)
    if not R:
        return DetectionMetrics(0.0, 0.0, 0.0, 1.0, 0.0, len(S), 0, 0)

    recall_terms = []
    detected_cases = 0
    for s in S:
        overlapping = [r for r in R if _overlap_len(s, r) > 0]
        if overlapping:
            detected_cases += 1
        covered = _union_len([(max(s[0], r[0]), min(s[1], r[1])) for r in overlapping]) if overlapping else 0
        recall_terms.append(covered / (s[1] - s[0]))
    recall = sum(recall_terms) / len(S)

    precision_terms = []
    for r in R:
        overlapping = [s for s in S if _overlap_len(s, r) > 0]
        covered = _union_len([(max(r[0], s[0]), min(r[1], s[1])) for s in overlapping]) if overlapping else 0
        precision_terms.append(covered / (r[1] - r[0]))
    precision = sum(precision_terms) / len(R)

    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    granularity_terms = [len([r for r in R if _overlap_len(s, r) > 0]) for s in S]
    detected = [g for g in granularity_terms if g > 0]
    granularity = (sum(detected) / len(detected)) if detected else 1.0

    plagdet = f1 / math.log2(1 + granularity) if granularity > 0 else 0.0

    return DetectionMetrics(
        precision=precision, recall=recall, f1=f1, granularity=granularity, plagdet=plagdet,
        num_ground_truth=len(S), num_detections=len(R), num_detected_cases=detected_cases,
    )
