"""Boilerplate and common-phrase filtering.

Two complementary signals:
1. Corpus document-frequency: n-grams that appear in a large fraction of
   indexed documents (acronym definitions, standard method phrasing,
   "the rest of this paper is organized as follows", template text) are
   automatically down-weighted.
2. A small built-in seed list of common academic phrases, useful even
   against a small demo-scale index where document-frequency stats alone
   are not yet reliable.

Both are reported back to the writer: "visible list of what was filtered
and why" (principle in the spec).
"""
from __future__ import annotations

from dataclasses import dataclass

from nermai.config import DEFAULT_MATCHING_CONFIG
from nermai.fingerprint.index import InvertedIndex
from nermai.fingerprint.winnow import ngram_set

SEED_COMMON_PHRASES = [
    "the rest of this paper is organized as follows",
    "the remainder of this paper is organized as follows",
    "in this paper we propose",
    "in this paper, we propose",
    "the experimental results show that",
    "the results show that",
    "related work section",
    "as shown in figure",
    "as shown in table",
    "to the best of our knowledge",
    "the main contributions of this paper are",
    "this paper is organized as follows",
    "we conduct extensive experiments",
    "achieves state of the art performance",
    "achieves state-of-the-art performance",
]


@dataclass
class BoilerplateReport:
    is_common_phrase: bool
    coverage_ratio: float  # fraction of the matched n-grams that are boilerplate
    matched_seed_phrases: list[str]
    reason: str


class BoilerplateFilter:
    def __init__(self, index: InvertedIndex, total_indexed_docs: int):
        self.index = index
        self.total_docs = max(total_indexed_docs, 1)
        self.cfg = DEFAULT_MATCHING_CONFIG
        self._seed_ngrams = [tuple(p.split()) for p in SEED_COMMON_PHRASES]

    def record_document(self, tokens: list[str]) -> set[int]:
        """Call once per indexed document at build time; returns the doc's distinct n-gram hashes
        so the caller can batch them into index.record_ngram_document_frequencies()."""
        return ngram_set(tokens, self.cfg.boilerplate_ngram_size)

    def _seed_phrase_matches(self, text_lower: str) -> list[str]:
        return [p for p in SEED_COMMON_PHRASES if p in text_lower]

    def evaluate(self, matched_tokens: list[str], matched_text: str) -> BoilerplateReport:
        seed_hits = self._seed_phrase_matches(matched_text.lower())

        n = self.cfg.boilerplate_ngram_size
        grams = [tuple(matched_tokens[i : i + n]) for i in range(max(0, len(matched_tokens) - n + 1))]
        if not grams:
            coverage = 0.0
        else:
            from nermai.fingerprint.winnow import hash_kgram

            boilerplate_count = 0
            for g in grams:
                h = hash_kgram(g)
                df = self.index.document_frequency(h)
                if (df / self.total_docs) >= self.cfg.boilerplate_doc_frequency_ratio:
                    boilerplate_count += 1
            coverage = boilerplate_count / len(grams)

        is_common = bool(seed_hits) or coverage >= self.cfg.boilerplate_coverage_for_common_phrase
        if seed_hits:
            reason = f"Matches a common academic phrase pattern: \"{seed_hits[0]}\"."
        elif coverage >= self.cfg.boilerplate_coverage_for_common_phrase:
            reason = (
                f"{coverage:.0%} of this match's phrasing appears in >="
                f"{self.cfg.boilerplate_doc_frequency_ratio:.0%} of indexed documents (likely boilerplate)."
            )
        else:
            reason = "Not flagged as boilerplate."
        return BoilerplateReport(is_common, coverage, seed_hits, reason)
