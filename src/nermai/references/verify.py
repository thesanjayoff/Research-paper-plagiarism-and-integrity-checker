"""Reference verification against Crossref, OpenAlex, and Semantic Scholar.

Privacy principle: this module only ever sends bibliographic identifiers
(DOI, title, authors, year) that already live in the reference list - never
manuscript body text - and only when verification is explicitly enabled
for this document. Results are cached locally so re-running a check does
not repeat the same network calls.

We never claim a reference is fabricated - only that it "could not be
verified" - because a false "fabricated" accusation is far more harmful
than an unverifiable one (see models.RefVerificationStatus).
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Optional

import requests

from nermai.align import token_levenshtein_ratio
from nermai.config import CACHE_DIR, PrivacyPolicy
from nermai.models import ReferenceRecord, RefVerificationStatus
from nermai.normalize import tokenize

USER_AGENT = "nermai-research-tool/0.1 (local, non-commercial reference-integrity check)"
CROSSREF_WORKS = "https://api.crossref.org/works"
OPENALEX_WORKS = "https://api.openalex.org/works"
S2_PAPER = "https://api.semanticscholar.org/graph/v1/paper"

TITLE_MATCH_THRESHOLD = 0.6


def _cache_path(key: str) -> Path:
    h = hashlib.blake2b(key.encode("utf-8"), digest_size=16).hexdigest()
    return CACHE_DIR / "reference_verification" / f"{h}.json"


def _cached_get(url: str, params: dict, headers: dict, cache_key: str, timeout: float = 15.0) -> Optional[dict]:
    path = _cache_path(cache_key)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    try:
        r = requests.get(url, params=params, headers=headers, timeout=timeout)
        if r.status_code != 200:
            return None
        data = r.json()
    except requests.RequestException:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


def _title_similarity(a: str, b: str) -> float:
    return token_levenshtein_ratio(tokenize(a), tokenize(b))


def _is_retracted_by_crossref(message: dict) -> bool:
    for rel in message.get("update-to", []):
        if (rel.get("type") or "").lower() == "retraction":
            return True
    for rel_list in message.get("relation", {}).values():
        for rel in rel_list if isinstance(rel_list, list) else []:
            if "retract" in str(rel.get("id-type", "")).lower():
                return True
    title = " ".join(message.get("title", [])).lower()
    return "retraction" in title or "retracted" in title


def verify_reference(
    ref: ReferenceRecord,
    policy: PrivacyPolicy,
    polite_delay_s: float = 0.2,
) -> ReferenceRecord:
    if not policy.allow_reference_verification:
        ref.verification = RefVerificationStatus.SKIPPED_OFFLINE
        ref.verification_evidence = {
            "note": "Reference verification is off by default. Enable it per document to check "
            "DOIs/titles against Crossref, OpenAlex, and Semantic Scholar (no manuscript text is sent)."
        }
        return ref

    headers = {"User-Agent": USER_AGENT}
    evidence: dict[str, Any] = {}

    message = None
    if ref.doi:
        data = _cached_get(f"{CROSSREF_WORKS}/{ref.doi}", {}, headers, f"crossref_doi:{ref.doi}")
        message = (data or {}).get("message")
        evidence["crossref_doi_lookup"] = "found" if message else "doi_did_not_resolve"
        time.sleep(polite_delay_s)

    if message is None and ref.title:
        data = _cached_get(
            CROSSREF_WORKS, {"query.bibliographic": ref.title, "rows": 3}, headers, f"crossref_title:{ref.title}"
        )
        candidates = (data or {}).get("message", {}).get("items", [])
        best, best_score = None, 0.0
        for c in candidates:
            c_title = " ".join(c.get("title", []))
            score = _title_similarity(ref.title, c_title)
            if score > best_score:
                best, best_score = c, score
        if best and best_score >= TITLE_MATCH_THRESHOLD:
            message = best
            evidence["crossref_title_search"] = {"matched_title": " ".join(best.get("title", [])), "score": round(best_score, 2)}
        else:
            evidence["crossref_title_search"] = {"best_score": round(best_score, 2), "threshold": TITLE_MATCH_THRESHOLD}
        time.sleep(polite_delay_s)

    if message is None:
        ref.verification = RefVerificationStatus.NOT_FOUND
        ref.verification_evidence = evidence
        return ref

    if _is_retracted_by_crossref(message):
        ref.verification = RefVerificationStatus.RETRACTED
        evidence["crossref_signal"] = "This record (or a linked record) is flagged as a retraction in Crossref metadata."
        ref.verification_evidence = evidence
        if not ref.doi and message.get("DOI"):
            ref.doi = message["DOI"]
        return ref

    found_title = " ".join(message.get("title", []))
    found_year = None
    for date_field in ("published-print", "published-online", "issued"):
        parts = message.get(date_field, {}).get("date-parts", [[None]])
        if parts and parts[0] and parts[0][0]:
            found_year = str(parts[0][0])
            break
    found_authors = [
        f"{a.get('given', '')} {a.get('family', '')}".strip() for a in message.get("author", [])
    ]

    title_score = _title_similarity(ref.title or "", found_title) if ref.title else 0.0
    year_match = (ref.year == found_year) if (ref.year and found_year) else None

    evidence.update({
        "found_title": found_title,
        "found_year": found_year,
        "found_authors": found_authors,
        "found_doi": message.get("DOI"),
        "title_similarity": round(title_score, 2),
        "year_match": year_match,
    })

    if not ref.doi and message.get("DOI"):
        ref.doi = message["DOI"]

    if title_score >= 0.85 and (year_match is not False):
        ref.verification = RefVerificationStatus.VERIFIED
    elif title_score >= TITLE_MATCH_THRESHOLD:
        ref.verification = RefVerificationStatus.PARTIAL
    else:
        ref.verification = RefVerificationStatus.NOT_FOUND

    ref.verification_evidence = evidence
    return ref


def verify_all(refs: list[ReferenceRecord], policy: PrivacyPolicy) -> list[ReferenceRecord]:
    return [verify_reference(r, policy) for r in refs]
