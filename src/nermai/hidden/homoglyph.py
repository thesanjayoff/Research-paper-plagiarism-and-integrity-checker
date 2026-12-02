"""Homoglyph detection and normalization.

A known evasion trick swaps a Latin letter for a visually identical
character from another script (Cyrillic 'a' U+0430 instead of Latin 'a'),
which can defeat exact-text matching without changing how the word looks
to a human reader. We normalize these before matching (so the trick
doesn't actually hide anything) and separately report every substitution
found, with its location, as a hidden-content finding.

The confusables table here is a deliberately small, maintained-by-hand set
covering the characters most likely to appear inside otherwise-Latin
academic text (not the full Unicode confusables database), which keeps
false positives low for a v1.
"""
from __future__ import annotations

import unicodedata

# Maps a look-alike codepoint -> the Latin letter it is commonly substituted for.
# Covers Cyrillic, Greek, and a few other scripts' letters that are near-identical
# to Latin letters at typical reading sizes.
CONFUSABLES: dict[str, str] = {
    # Cyrillic -> Latin
    "а": "a", "А": "A",
    "е": "e", "Е": "E",
    "о": "o", "О": "O",
    "р": "p", "Р": "P",
    "с": "c", "С": "C",
    "у": "y", "у": "y",
    "х": "x", "х": "x",
    "в": "b",  # visually b/v-ish in some fonts; kept conservative
    "н": "h",
    "м": "m",
    "т": "t",
    "і": "i", "І": "I",
    "ј": "j",
    "һ": "h",
    "ѕ": "s",
    "Ι": "I", "Α": "A", "Β": "B", "Ε": "E",
    "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K",
    "Μ": "M", "Ν": "N", "Ο": "O", "Ρ": "P",
    "Τ": "T", "Χ": "X", "Υ": "Y",
    "ο": "o",  # Greek omicron
    "Α": "A",
    # Fullwidth / other lookalikes occasionally seen from copy-paste
    "ａ": "a", "ｅ": "e", "ｏ": "o",
}

CYRILLIC_RANGE = (0x0400, 0x04FF)
GREEK_RANGE = (0x0370, 0x03FF)


def _script_hint(ch: str) -> str:
    cp = ord(ch)
    if CYRILLIC_RANGE[0] <= cp <= CYRILLIC_RANGE[1]:
        return "Cyrillic"
    if GREEK_RANGE[0] <= cp <= GREEK_RANGE[1]:
        return "Greek"
    return "other"


def detect_homoglyphs(text: str) -> list[tuple[int, str, str, str]]:
    """Returns [(char_offset, original_char, latin_equivalent, script)] for each
    confusable character found inside a run of otherwise-Latin/ASCII text."""
    findings = []
    n = len(text)
    for i, ch in enumerate(text):
        if ch in CONFUSABLES:
            left = text[max(0, i - 3) : i]
            right = text[i + 1 : i + 4]
            if any(c.isascii() and c.isalpha() for c in left) or any(c.isascii() and c.isalpha() for c in right):
                findings.append((i, ch, CONFUSABLES[ch], _script_hint(ch)))
    return findings


def normalize_homoglyphs(text: str) -> str:
    """Replaces every known confusable with its Latin equivalent (for matching)."""
    return "".join(CONFUSABLES.get(ch, ch) for ch in text)
