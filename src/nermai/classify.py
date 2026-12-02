"""Citation-aware classification of a single match, following principle #1:
a similarity score is never shown alone. Every match gets one of the eight
match types, a confidence, and a plain-language rationale, and the writer
can always re-classify it (see MatchSpan.user_override).
"""
from __future__ import annotations

from nermai.boilerplate import BoilerplateReport
from nermai.config import DEFAULT_MATCHING_CONFIG
from nermai.models import MatchMethod, MatchType, Span


def classify_match(
    draft_span: Span,
    similarity: float,
    method: MatchMethod,
    source_collection: str,
    boilerplate: BoilerplateReport | None = None,
) -> tuple[MatchType, float, str]:
    cfg = DEFAULT_MATCHING_CONFIG
    has_citation = bool(draft_span.citation_markers)

    if source_collection == "my_earlier_papers":
        return (
            MatchType.SELF_OVERLAP,
            0.9,
            "This text overlaps with one of your own earlier papers (self-overlap check), "
            "not an external source. Review for self-plagiarism/redundant-publication policy, "
            "not for integrity of authorship.",
        )

    if boilerplate is not None and boilerplate.is_common_phrase:
        return (
            MatchType.COMMON_PHRASE,
            0.7,
            "Filtered as a common academic phrase or boilerplate: " + boilerplate.reason,
        )

    if source_collection == "my_references":
        return (
            MatchType.OWN_REFERENCE_OVERLAP,
            0.8,
            "This text overlaps with a paper already in your own reference list. "
            "Check that it is quoted or paraphrased with a citation, as appropriate.",
        )

    if draft_span.is_quoted and has_citation:
        return (
            MatchType.QUOTED_CITED,
            0.85,
            "Marked as a quotation in the draft and a citation marker is present nearby - "
            "this is how properly attributed quotation should look.",
        )

    if method == MatchMethod.LEXICAL_ALIGNMENT and similarity >= cfg.verbatim_similarity_threshold:
        if has_citation:
            return (
                MatchType.CITED_PARAPHRASE,
                0.6,
                f"Wording is {similarity:.0%} identical to the source and a citation is present, "
                "but the text is not marked as a quotation. If this is meant to be a direct quote, "
                "add quotation marks; otherwise paraphrase it further in your own words.",
            )
        return (
            MatchType.UNCITED_VERBATIM,
            0.85,
            f"Wording is {similarity:.0%} identical to the source and no citation marker was found "
            "nearby. This needs either a citation with quotation marks, or substantial rewriting.",
        )

    if has_citation:
        return (
            MatchType.CITED_PARAPHRASE,
            0.55,
            "A citation is present and the wording is close but not identical to the source - "
            "a close paraphrase with attribution. Often acceptable, but worth a manual check that "
            "it is not too close to the original phrasing (patchwriting).",
        )

    if method == MatchMethod.SEMANTIC:
        return (
            MatchType.UNCITED_PARAPHRASE,
            min(0.5, similarity),
            "No shared wording was found, but the *meaning* closely matches a source passage and "
            "no citation marker is nearby. This is a lower-confidence signal - verify by reading "
            "both passages side by side.",
        )

    if similarity >= 0.5:
        return (
            MatchType.UNCITED_PARAPHRASE,
            0.5,
            f"Wording overlaps moderately ({similarity:.0%}) with the source and no citation was "
            "found nearby - review whether this needs attribution.",
        )

    return (
        MatchType.UNCLEAR,
        0.3,
        "The signal here is weak or ambiguous - please review this one manually.",
    )
