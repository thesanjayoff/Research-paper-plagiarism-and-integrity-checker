"""Checks in-text citation markers against the parsed reference list:
uncited references, citations with no matching entry, duplicate entries,
numbering that does not follow order of first appearance, and claims that
read like they need a citation but have none nearby (a suggestion, never
an accusation).
"""
from __future__ import annotations

import re

from nermai.models import ParsedDocument, ReferenceRecord, SectionType, StyleIssue, StyleIssueKind, new_id
from nermai.normalize import split_sentences

NUMERIC_MARKER_RE = re.compile(r"\[\s*(\d+(?:\s*[-–,]\s*\d+)*)\s*\]")
RESULT_CLAIM_RE = re.compile(
    r"\b(\d+(\.\d+)?\s?%|\bsignificant(ly)?\b|\boutperform|\bstate[- ]of[- ]the[- ]art\b|\bimprov(e|es|ed|ement)\b)",
    re.IGNORECASE,
)


def _expand_marker(marker_text: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"[,–-]", marker_text):
        part = part.strip()
        if part.isdigit():
            nums.append(int(part))
    # handle ranges like "3-5" explicitly (the split above already separates endpoints;
    # reconstruct ranges only when the original had exactly a dash between two numbers)
    range_m = re.match(r"^\s*(\d+)\s*[-–]\s*(\d+)\s*$", marker_text.strip())
    if range_m:
        lo, hi = int(range_m.group(1)), int(range_m.group(2))
        if hi >= lo and hi - lo < 50:
            return list(range(lo, hi + 1))
    return nums


def check_citation_consistency(doc: ParsedDocument, refs: list[ReferenceRecord], max_items: int = 12) -> list[StyleIssue]:
    issues: list[StyleIssue] = []
    body_spans = [s for s in doc.spans if s.section not in (SectionType.REFERENCE_LIST, SectionType.EQUATION)]

    first_seen_order: list[int] = []
    cited_numbers: set[int] = set()
    marker_first_location = {}

    for span in body_spans:
        for m in NUMERIC_MARKER_RE.finditer(span.text):
            for n in _expand_marker(m.group(1)):
                cited_numbers.add(n)
                if n not in marker_first_location:
                    marker_first_location[n] = span.location
                if n not in first_seen_order:
                    first_seen_order.append(n)

    ref_numbers = {r.order_in_list for r in refs}

    uncited = sorted(ref_numbers - cited_numbers)[:max_items]
    for n in uncited:
        ref = next(r for r in refs if r.order_in_list == n)
        issues.append(StyleIssue(
            issue_id=new_id("issue"), kind=StyleIssueKind.STRUCTURE,
            message=f"Reference [{n}] ({(ref.title or ref.raw_text)[:60]}) is never cited in the text.",
            suggestion="Cite it where relevant, or remove it from the reference list.",
            location=body_spans[0].location if body_spans else doc.spans[0].location if doc.spans else None,
            explanation="Every entry in an IEEE-style reference list is expected to be cited at least once.",
        ))

    undefined = sorted(cited_numbers - ref_numbers)[:max_items]
    for n in undefined:
        issues.append(StyleIssue(
            issue_id=new_id("issue"), kind=StyleIssueKind.STRUCTURE,
            message=f"Citation [{n}] has no matching entry in the reference list.",
            suggestion="Add the missing reference, or fix the citation number if this was a typo.",
            location=marker_first_location.get(n),
            explanation="Every in-text numeric citation should resolve to a reference-list entry.",
        ))

    seen_titles: dict[str, int] = {}
    for r in refs:
        key = (r.doi or "").lower() or (r.title or "").strip().lower()
        if not key:
            continue
        if key in seen_titles:
            issues.append(StyleIssue(
                issue_id=new_id("issue"), kind=StyleIssueKind.STRUCTURE,
                message=f"References [{seen_titles[key]}] and [{r.order_in_list}] appear to be duplicate entries.",
                suggestion="Merge them into a single reference and renumber citations accordingly.",
                location=None,
                explanation="Same title/DOI found in two different reference-list entries.",
            ))
        else:
            seen_titles[key] = r.order_in_list

    out_of_order = [n for i, n in enumerate(first_seen_order, start=1) if n != i]
    if out_of_order and len(out_of_order) <= max_items:
        issues.append(StyleIssue(
            issue_id=new_id("issue"), kind=StyleIssueKind.STRUCTURE,
            message=(
                "Citation numbers do not strictly follow order of first appearance in the text "
                f"(first few out of order: {out_of_order[:5]})."
            ),
            suggestion="IEEE style numbers references in the order they are first cited - renumber if this was unintentional.",
            location=None,
            explanation="This is a common side-effect of reordering sections after citing; it's a style note, not necessarily an error.",
        ))

    claim_count = 0
    for span in body_spans:
        if span.section != SectionType.BODY or claim_count >= max_items:
            continue
        for sentence in split_sentences(span.text):
            if claim_count >= max_items:
                break
            if RESULT_CLAIM_RE.search(sentence) and not NUMERIC_MARKER_RE.search(sentence):
                issues.append(StyleIssue(
                    issue_id=new_id("issue"), kind=StyleIssueKind.STRUCTURE,
                    message=f"This sentence states a specific result or comparison with no citation nearby: \"{sentence[:90]}\"",
                    suggestion="Consider adding a citation if this claim relies on prior work, or your own cited results.",
                    location=span.location,
                    explanation="Heuristic suggestion only - many such sentences are fine uncited (e.g. your own new result).",
                ))
                claim_count += 1

    return issues
