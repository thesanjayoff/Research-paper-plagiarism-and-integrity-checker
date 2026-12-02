"""Smith-Waterman-style local token alignment: finds the best-matching
contiguous run between a draft passage and a candidate source passage,
tolerating insertions, deletions and substitutions - which is what makes it
catch light edits and patchwriting that exact/hash matching would miss.

This is our own implementation of the classic local-alignment recurrence
(Smith & Waterman, 1981), applied to token sequences instead of amino acids.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from nermai.config import DEFAULT_MATCHING_CONFIG


@dataclass
class Alignment:
    a_start: int
    a_end: int  # exclusive
    b_start: int
    b_end: int  # exclusive
    score: int
    identical_tokens: int
    aligned_length: int

    @property
    def similarity(self) -> float:
        if self.aligned_length == 0:
            return 0.0
        return self.identical_tokens / self.aligned_length


def _tokens_equal(a: str, b: str) -> bool:
    return a == b


def _score_matrix(
    a: list[str], b: list[str], match: int, mismatch: int, gap: int
) -> tuple[np.ndarray, np.ndarray]:
    n, m = len(a), len(b)
    H = np.zeros((n + 1, m + 1), dtype=np.int32)
    # direction: 0=stop, 1=diag, 2=up, 3=left
    D = np.zeros((n + 1, m + 1), dtype=np.int8)
    for i in range(1, n + 1):
        ai = a[i - 1]
        row_prev = H[i - 1]
        row_cur = H[i]
        for j in range(1, m + 1):
            s = match if _tokens_equal(ai, b[j - 1]) else mismatch
            diag = row_prev[j - 1] + s
            up = row_prev[j] + gap
            left = row_cur[j - 1] + gap
            best = 0
            d = 0
            if diag > best:
                best, d = diag, 1
            if up > best:
                best, d = up, 2
            if left > best:
                best, d = left, 3
            row_cur[j] = best
            D[i, j] = d
    return H, D


def _traceback(H: np.ndarray, D: np.ndarray, a: list[str], b: list[str], i: int, j: int) -> Alignment:
    end_i, end_j = i, j
    identical = 0
    aligned_len = 0
    while i > 0 and j > 0 and H[i, j] > 0:
        d = D[i, j]
        if d == 1:
            if _tokens_equal(a[i - 1], b[j - 1]):
                identical += 1
            aligned_len += 1
            i -= 1
            j -= 1
        elif d == 2:
            aligned_len += 1
            i -= 1
        elif d == 3:
            aligned_len += 1
            j -= 1
        else:
            break
    return Alignment(
        a_start=i, a_end=end_i, b_start=j, b_end=end_j,
        score=int(H[end_i, end_j]), identical_tokens=identical, aligned_length=max(aligned_len, 1),
    )


def local_align(
    tokens_a: list[str],
    tokens_b: list[str],
    match_score: int | None = None,
    mismatch_penalty: int | None = None,
    gap_penalty: int | None = None,
    min_score: int | None = None,
    max_alignments: int = 3,
) -> list[Alignment]:
    """Finds up to `max_alignments` non-overlapping local alignments, best first."""
    cfg = DEFAULT_MATCHING_CONFIG
    match_score = match_score if match_score is not None else cfg.local_alignment_match_score
    mismatch_penalty = mismatch_penalty if mismatch_penalty is not None else cfg.local_alignment_mismatch_penalty
    gap_penalty = gap_penalty if gap_penalty is not None else cfg.local_alignment_gap_penalty
    min_score = min_score if min_score is not None else cfg.local_alignment_min_score

    if not tokens_a or not tokens_b:
        return []
    # Safety guard: SW is O(n*m); very long spans should be chunked upstream.
    if len(tokens_a) * len(tokens_b) > 4_000_000:
        return []

    H, D = _score_matrix(tokens_a, tokens_b, match_score, mismatch_penalty, gap_penalty)
    results: list[Alignment] = []

    for _ in range(max_alignments):
        idx = np.unravel_index(np.argmax(H), H.shape)
        best_score = H[idx]
        if best_score < min_score:
            break
        aln = _traceback(H, D, tokens_a, tokens_b, int(idx[0]), int(idx[1]))
        results.append(aln)
        # zero out the used region so the next iteration finds a different alignment
        H[aln.a_start : aln.a_end + 1, aln.b_start : aln.b_end + 1] = 0

    return results


def token_levenshtein_ratio(a: list[str], b: list[str]) -> float:
    """1 - normalized edit distance; used to distinguish verbatim vs. light-edit vs. heavy paraphrase."""
    n, m = len(a), len(b)
    if n == 0 and m == 0:
        return 1.0
    if n == 0 or m == 0:
        return 0.0
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        cur = [i] + [0] * m
        for j in range(1, m + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    distance = prev[m]
    return 1.0 - (distance / max(n, m))
