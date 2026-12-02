"""Text normalization shared by fingerprinting, alignment, and semantic
matching. Keeps normalization decisions in one place so every stage of the
pipeline treats "the same sentence" the same way.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from nermai.parsing.base import AUTHOR_YEAR_RE, CITATION_MARKER_RE

ZERO_WIDTH_CHARS = "​‌‍⁠﻿"
ZERO_WIDTH_RE = re.compile("[" + ZERO_WIDTH_CHARS + "]")

HYPHEN_LINEBREAK_RE = re.compile(r"(\w)-\s*\n\s*(\w)")
HYPHEN_SOFTWRAP_RE = re.compile(r"(\w)-\s{1,2}([a-z])")

NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)*\b")

ABBREV_NO_SPLIT = {
    "fig", "figs", "eq", "eqs", "ref", "refs", "sec", "secs", "no", "nos",
    "vol", "al", "e.g", "i.e", "etc", "cf", "approx", "dr", "mr", "mrs", "ms",
    "prof", "vs", "resp",
}

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")

# A deliberately small, built-in stopword list (no external corpus dependency).
STOPWORDS = frozenset(
    """a an the this that these those of in on at by for with without to from
    into onto over under again further then once here there when where why how
    all any both each few more most other some such no nor not only own same so
    than too very can will just should now is are was were be been being have
    has had do does did doing and or but if because as until while it its they
    them their he she his her we our you your i me my""".split()
)

TECHNICAL_ACRONYM_RE = re.compile(r"^[A-Z]{2,}[A-Za-z0-9]*$|^[A-Za-z]+[-][A-Za-z0-9]+$")

_SUFFIXES = (
    ("ational", "ate"), ("tional", "tion"), ("ization", "ize"), ("ousness", "ous"),
    ("iveness", "ive"), ("fulness", "ful"), ("ingly", ""), ("edly", ""),
    ("ational", "ate"), ("ing", ""), ("edly", ""), ("ies", "y"), ("ied", "y"),
    ("ed", ""), ("es", ""), ("s", ""), ("ly", ""),
)


@dataclass
class NormalizedText:
    original: str
    cleaned: str  # unicode-normalized, zero-width-stripped, hyphenation-repaired
    tokens: list[str]  # lowercased word tokens used for fingerprinting
    citation_marker_spans: list[tuple[int, int]]  # positions (in `cleaned`) of citation markers


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def strip_zero_width(text: str) -> str:
    return ZERO_WIDTH_RE.sub("", text)


def repair_hyphenation(text: str) -> str:
    text = HYPHEN_LINEBREAK_RE.sub(r"\1\2", text)
    text = HYPHEN_SOFTWRAP_RE.sub(r"\1\2", text)
    return text


def fold_case(text: str) -> str:
    return text.casefold()


def mask_numbers(text: str, placeholder: str = " <num> ") -> str:
    return NUMBER_RE.sub(placeholder, text)


def strip_citation_markers(text: str) -> tuple[str, list[tuple[int, int]]]:
    spans: list[tuple[int, int]] = [(m.start(), m.end()) for m in CITATION_MARKER_RE.finditer(text)]
    spans += [(m.start(), m.end()) for m in AUTHOR_YEAR_RE.finditer(text)]
    spans.sort()
    out_chars = list(text)
    for start, end in spans:
        for i in range(start, end):
            out_chars[i] = " "
    return "".join(out_chars), spans


_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-']*")


def tokenize(text: str, keep_technical_terms: bool = True) -> list[str]:
    tokens = _WORD_RE.findall(text)
    if keep_technical_terms:
        return [t if TECHNICAL_ACRONYM_RE.match(t) else t.lower() for t in tokens]
    return [t.lower() for t in tokens]


def tokenize_with_offsets(text: str) -> list[tuple[str, int, int]]:
    """Like tokenize(), but also returns each token's (start, end) character offset in `text`."""
    out = []
    for m in _WORD_RE.finditer(text):
        tok = m.group(0)
        tok = tok if TECHNICAL_ACRONYM_RE.match(tok) else tok.lower()
        out.append((tok, m.start(), m.end()))
    return out


def remove_stopwords(tokens: list[str]) -> list[str]:
    return [t for t in tokens if t.lower() not in STOPWORDS]


def light_stem(token: str) -> str:
    """A small, deliberately simple suffix-stripper (not full Porter stemming)."""
    if TECHNICAL_ACRONYM_RE.match(token):
        return token  # never stem acronyms / hyphenated technical terms
    low = token.lower()
    if len(low) <= 4:
        return low
    for suffix, replacement in _SUFFIXES:
        if low.endswith(suffix) and len(low) - len(suffix) >= 3:
            return low[: -len(suffix)] + replacement
    return low


def normalize_for_matching(
    text: str,
    strip_citations: bool = True,
    use_stopwords: bool = False,
    use_stemming: bool = False,
) -> NormalizedText:
    cleaned = nfkc(text)
    cleaned = strip_zero_width(cleaned)
    cleaned = repair_hyphenation(cleaned)
    marker_spans: list[tuple[int, int]] = []
    if strip_citations:
        cleaned, marker_spans = strip_citation_markers(cleaned)
    tokens = tokenize(cleaned)
    if use_stopwords:
        tokens = remove_stopwords(tokens)
    if use_stemming:
        tokens = [light_stem(t) for t in tokens]
    else:
        tokens = [t.lower() if not TECHNICAL_ACRONYM_RE.match(t) else t for t in tokens]
    return NormalizedText(original=text, cleaned=cleaned, tokens=tokens, citation_marker_spans=marker_spans)


def split_sentences(text: str) -> list[str]:
    """Regex-based sentence splitter that avoids breaking on common academic abbreviations."""
    protected = text
    for abbr in ABBREV_NO_SPLIT:
        pattern = re.compile(rf"(?i)\b{re.escape(abbr)}\.\s")
        # Replace via a function (not a static lowercase string) so the abbreviation's
        # original case (e.g. "Fig.") survives - a plain re.sub(..., f"{abbr}.\x01", ...)
        # would silently lowercase every occurrence.
        protected = pattern.sub(lambda m: m.group(0)[:-1] + "\u0001", protected)
    rough = SENTENCE_SPLIT_RE.split(protected)
    return [s.replace("\u0001", " ").strip() for s in rough if s.strip()]
