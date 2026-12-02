"""IEEE reference-style checking.

The spec's ideal is a full CSL ("IEEE" style) render-and-diff. We instead
check the specific, concretely-verifiable IEEE formatting conventions
directly against the raw reference text - author initials-first order,
"and" before the final author, standard abbreviations (vol./no./pp.),
and DOI placement - and say exactly which convention each difference
violates. This is a deliberate simplification: it is accurate for the
rules it checks, but is not a full style-sheet render/diff.
"""
from __future__ import annotations

import re

from nermai.models import ReferenceRecord

INITIALS_LAST_RE = re.compile(r"^[A-Z]\.(?:\s?[A-Z]\.)*\s+[A-Z][A-Za-zÀ-ɏ'\-]+(?:\s[A-Z][A-Za-z\-]+)?$")
REVERSED_NAME_RE = re.compile(r"^[A-Z][A-Za-zÀ-ɏ'\-]+,\s*[A-Z]\.")

SPELLED_OUT_ABBREVIATIONS = {
    r"\bvolume\b": "vol.",
    r"\bnumber\b": "no.",
    r"\bpages\b": "pp.",
    r"\bpage\b": "p.",
    r"\beditor\b": "ed.",
    r"\beditors\b": "eds.",
}


def check_ieee_style(ref: ReferenceRecord) -> list[str]:
    diffs: list[str] = []
    raw = ref.raw_text

    if ref.authors:
        if len(ref.authors) > 1 and " and " not in raw and " & " not in raw:
            diffs.append("IEEE style joins the last two authors with \"and\" - none was found.")
        for author in ref.authors:
            a = author.strip().rstrip(",")
            if REVERSED_NAME_RE.match(a):
                diffs.append(
                    f"Author \"{a}\" appears as \"Last, F.\" - IEEE style lists initials before the "
                    "surname (\"F. Last\")."
                )
            elif a and not INITIALS_LAST_RE.match(a) and len(a.split()) > 1:
                diffs.append(f"Author \"{a}\" does not match the IEEE \"F. M. Last\" initials-first pattern.")

    for pattern, correct in SPELLED_OUT_ABBREVIATIONS.items():
        if re.search(pattern, raw, flags=re.IGNORECASE):
            diffs.append(f"IEEE style abbreviates this as \"{correct}\" rather than spelling it out.")

    if ref.title and f'"{ref.title}' not in raw and f"“{ref.title}" not in raw:
        diffs.append("Title should appear in quotation marks, in sentence case, followed by a comma inside the quotes.")

    if ref.doi:
        if re.search(r"https?://doi\.org/", raw, re.IGNORECASE):
            pass  # acceptable alternate IEEE-recognized form
        elif not re.search(r"\bdoi\s*:?\s*10\.", raw, re.IGNORECASE):
            diffs.append(f'DOI should be listed as "doi: {ref.doi}" (or as a doi.org URL), near the end of the entry.')

    if ref.volume and "vol." not in raw.lower() and "vol " not in raw.lower():
        diffs.append(f'Volume "{ref.volume}" should be preceded by the abbreviation "vol.".')

    if ref.pages and "pp." not in raw.lower() and re.search(r"\bp\.\s*\d", raw, re.IGNORECASE) is None:
        diffs.append(f'Page range "{ref.pages}" should be preceded by "pp." (or "p." for a single page).')

    return diffs


def annotate_ieee_style(refs: list[ReferenceRecord]) -> list[ReferenceRecord]:
    for r in refs:
        r.ieee_style_diffs = check_ieee_style(r)
    return refs
