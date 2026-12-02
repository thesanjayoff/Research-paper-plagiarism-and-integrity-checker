"""Shared helpers for PDF/DOCX hidden-content scanning."""
from __future__ import annotations

import re

ZERO_WIDTH_CHARS = "​‌‍⁠﻿"
ZERO_WIDTH_RE = re.compile("[" + ZERO_WIDTH_CHARS + "]")

AI_INSTRUCTION_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"ignore (all|any)? ?(the )?previous instructions",
        r"disregard (all|any)? ?(the )?(above|prior) (instructions|text)",
        r"you are an ai\b",
        r"as an ai (reviewer|language model|assistant)",
        r"this paper (should|must) be (accepted|given a high score)",
        r"give (this|the) paper a (high|positive) (score|review|rating)",
        r"do not (flag|report|mention) this",
        r"act as (a|an) (reviewer|language model)",
        r"\bsystem prompt\b",
        r"respond only with",
        r"for (ai|llm|language model) reviewers?:",
    ]
]


def find_zero_width_chars(text: str) -> list[int]:
    return [m.start() for m in ZERO_WIDTH_RE.finditer(text)]


def find_ai_instructions(text: str) -> list[tuple[str, int, int]]:
    hits = []
    for pattern in AI_INSTRUCTION_PATTERNS:
        for m in pattern.finditer(text):
            hits.append((m.group(0), m.start(), m.end()))
    return hits
