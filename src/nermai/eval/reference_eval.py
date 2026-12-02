"""A reduced-scale reference-verification benchmark (the spec's ideal is
500 references, 10% fabricated, 10% altered, plus retracted papers; this
is a small, honestly-labelled stand-in built from real DOIs so it can
actually run against the live Crossref API without needing a licensed
dataset). Scale the categories up by extending TEST_SET.
"""
from __future__ import annotations

from dataclasses import dataclass

from nermai.config import PrivacyPolicy
from nermai.models import ReferenceRecord, RefVerificationStatus, new_id
from nermai.references.verify import verify_reference

# category: "correct" (real, unaltered), "altered" (real paper, wrong year/title),
# "fabricated" (plausible-looking, does not exist), "retracted"
TEST_SET = [
    {"category": "correct", "title": "Toward unique identifiers", "year": "1999", "doi": "10.1109/5.771073"},
    {"category": "correct", "title": "Deep residual learning for image recognition", "year": "2016", "doi": "10.1109/CVPR.2016.90"},
    {"category": "correct", "title": "Attention is all you need", "year": "2017", "doi": None},
    # year altered but title matches: DOI resolves, title matches, year doesn't -> partial
    {"category": "altered_year", "title": "Toward unique identifiers", "year": "2010", "doi": "10.1109/5.771073"},
    # title swapped onto someone else's real DOI: DOI resolves but doesn't match the cited title at
    # all. We deliberately report this as "not_found" (unverifiable), not "this citation is fabricated
    # or doctored" - see the module docstring on verify.py's never-claim-fabrication policy.
    {"category": "mismatched_doi", "title": "A completely different title entirely", "year": "1999", "doi": "10.1109/5.771073"},
    {"category": "fabricated", "title": "Quantum Blockchain Synergy for Neural IoT Optimization Frameworks", "year": "2022", "doi": None},
    {"category": "fabricated", "title": "A Study of Nonexistent Cross-Layer Protocols for Imaginary Networks", "year": "2021", "doi": None},
    {"category": "retracted", "title": "Ileal-lymphoid-nodular hyperplasia, non-specific colitis, and pervasive developmental disorder in children",
     "year": "1998", "doi": "10.1016/S0140-6736(97)11096-0"},
]

EXPECTED_STATUS = {
    "correct": RefVerificationStatus.VERIFIED,
    "altered_year": RefVerificationStatus.PARTIAL,
    "mismatched_doi": RefVerificationStatus.NOT_FOUND,
    "fabricated": RefVerificationStatus.NOT_FOUND,
    "retracted": RefVerificationStatus.RETRACTED,
}


@dataclass
class ReferenceEvalResult:
    category: str
    title: str
    expected: str
    actual: str
    correct: bool


def run_reference_benchmark() -> list[ReferenceEvalResult]:
    policy = PrivacyPolicy(allow_reference_verification=True)
    results = []
    for entry in TEST_SET:
        ref = ReferenceRecord(
            ref_id=new_id("ref"), raw_text=f'"{entry["title"]}," {entry["year"]}.',
            order_in_list=0, title=entry["title"], year=entry["year"], doi=entry["doi"],
        )
        verify_reference(ref, policy)
        expected = EXPECTED_STATUS[entry["category"]]
        results.append(ReferenceEvalResult(
            category=entry["category"], title=entry["title"], expected=expected.value,
            actual=ref.verification.value, correct=(ref.verification == expected),
        ))
    return results


def summarize(results: list[ReferenceEvalResult]) -> dict[str, dict]:
    by_cat: dict[str, dict] = {}
    for r in results:
        cat = by_cat.setdefault(r.category, {"total": 0, "correct": 0})
        cat["total"] += 1
        cat["correct"] += int(r.correct)
    return by_cat
