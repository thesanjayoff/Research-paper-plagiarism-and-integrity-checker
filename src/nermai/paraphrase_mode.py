"""Learn-to-paraphrase mode.

For a flagged passage: show the source, help the writer understand it in
their own words, ask them to restate it from understanding (not by editing
the source text), then check the result for lexical overlap and meaning
drift. This module never generates a rewrite for the writer to paste -
that would be exactly the "paraphrasing tool to defeat checkers" the
privacy/no-evasion principle rules out. The only generated text is a list
of key terms pulled from the source, to prompt recall, not a paraphrase.
"""
from __future__ import annotations

from dataclasses import dataclass

from nermai.align import token_levenshtein_ratio
from nermai.models import MatchSpan
from nermai.normalize import STOPWORDS, tokenize
from nermai.semantic.embed import Embedder

OVERLAP_TOO_CLOSE = 0.55
MEANING_TOO_DIFFERENT = 0.25


def key_terms(source_text: str, top_n: int = 8) -> list[str]:
    """Surfaces the source's own key terms (not a rewrite) to prompt recall."""
    tokens = tokenize(source_text)
    counts: dict[str, int] = {}
    for t in tokens:
        low = t.lower()
        if low in STOPWORDS or len(low) <= 3:
            continue
        counts[low] = counts.get(low, 0) + 1
    return [w for w, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:top_n]]


@dataclass
class ParaphraseCheckResult:
    lexical_overlap: float
    meaning_similarity: float
    too_close_to_source: bool
    possible_meaning_drift: bool
    message: str
    reminder: str = "Remember to cite the source - restating an idea in your own words still needs attribution."


def check_rewrite(source_text: str, writer_rewrite: str, embedder: Embedder | None = None) -> ParaphraseCheckResult:
    source_tokens = tokenize(source_text)
    rewrite_tokens = tokenize(writer_rewrite)

    overlap = token_levenshtein_ratio(source_tokens, rewrite_tokens)

    embedder = embedder or Embedder()
    import numpy as np

    vecs = embedder.encode([source_text, writer_rewrite])
    a, b = vecs[0], vecs[1]
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1e-9
    meaning_sim = float((a @ b) / denom)

    too_close = overlap >= OVERLAP_TOO_CLOSE
    drifted = meaning_sim < MEANING_TOO_DIFFERENT

    if too_close:
        message = (
            f"Your rewrite is still {overlap:.0%} similar in wording to the source. Try explaining the idea "
            "from memory, in your own sentence structure, rather than swapping individual words."
        )
    elif drifted:
        message = (
            "Your rewrite's wording is quite different from the source, but it may also have drifted away from "
            "the original idea - re-read the source and check your version still captures the same point."
        )
    else:
        message = "This looks like a genuine paraphrase in your own words. Don't forget the citation."

    return ParaphraseCheckResult(
        lexical_overlap=overlap,
        meaning_similarity=meaning_sim,
        too_close_to_source=too_close,
        possible_meaning_drift=drifted,
        message=message,
    )


def start_session(match: MatchSpan) -> dict:
    return {
        "source_title": match.source.title,
        "source_text": match.source_text,
        "draft_text": match.draft_text,
        "key_terms_hint": key_terms(match.source_text),
        "instructions": (
            "Read the source passage, then close it and restate the idea in your own words based on your "
            "understanding - don't edit the source text directly. Quote it instead if the exact wording matters."
        ),
    }
