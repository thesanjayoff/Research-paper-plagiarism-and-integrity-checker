"""Academic style and clarity checks: long sentences, passive voice, vague
words, hedging, repeated words, undefined acronyms, inconsistent
terminology/tense, and vague pronoun references. Each flagged issue has an
explanation and a suggestion the writer can accept or reject - nothing is
changed automatically.
"""
from __future__ import annotations

import re
from collections import Counter

from nermai.models import ParsedDocument, SectionType, StyleIssue, StyleIssueKind, new_id
from nermai.normalize import split_sentences

LONG_SENTENCE_WORDS = 40

IRREGULAR_PAST_PARTICIPLES = {
    "done", "made", "given", "taken", "shown", "known", "written", "built",
    "seen", "found", "held", "sent", "kept", "brought", "chosen", "drawn",
    "set", "used", "proposed",
}
PASSIVE_RE = re.compile(
    r"\b(is|are|was|were|be|been|being)\s+(\w+ed\b|" + "|".join(IRREGULAR_PAST_PARTICIPLES) + r")\b",
    re.IGNORECASE,
)

VAGUE_WORDS = ["various", "several", "a lot of", "lots of", "stuff", "things", "basically",
               "very", "really", "quite", "somewhat", "kind of", "sort of", "numerous"]
HEDGING_WORDS = ["might", "may", "could possibly", "it seems that", "perhaps", "it is possible that",
                 "it could be argued", "to some extent"]

VAGUE_REF_RE = re.compile(r"^(This|It|These|They|That)\s+(is|are|was|were|shows?|means?|demonstrates?)\b", re.IGNORECASE)

TERMINOLOGY_PAIRS = [
    ("dataset", "data set"), ("email", "e-mail"), ("nonlinear", "non-linear"),
    ("preprocessing", "pre-processing"), ("real-time", "real time"), ("online", "on-line"),
    ("worldwide", "world-wide"), ("setup", "set up"),
]

ACRONYM_RE = re.compile(r"\b[A-Z]{2,6}\b")
EXPANSION_BEFORE_RE = re.compile(r"\(([A-Z]{2,6})\)")


def _issue(kind: StyleIssueKind, message: str, suggestion, location, explanation: str) -> StyleIssue:
    return StyleIssue(new_id("issue"), kind, message, suggestion, location, explanation)


def check_style(doc: ParsedDocument, custom_vocabulary: set[str] | None = None, max_per_kind: int = 15) -> list[StyleIssue]:
    custom_vocabulary = custom_vocabulary or set()
    issues: list[StyleIssue] = []
    counts: Counter[StyleIssueKind] = Counter()

    def add(kind: StyleIssueKind, *args) -> bool:
        if counts[kind] >= max_per_kind:
            return False
        issues.append(_issue(kind, *args))
        counts[kind] += 1
        return True

    seen_acronym_expanded: set[str] = set()
    seen_acronym_used: set[str] = set()
    terminology_forms_seen: dict[str, set[str]] = {}

    body_spans = [s for s in doc.spans if s.section in (SectionType.BODY, SectionType.ABSTRACT, SectionType.ACKNOWLEDGMENT)]

    for span in body_spans:
        text = span.text
        for expansion_match in EXPANSION_BEFORE_RE.finditer(text):
            seen_acronym_expanded.add(expansion_match.group(1))

        for acro_match in ACRONYM_RE.finditer(text):
            acro = acro_match.group(0)
            if acro in custom_vocabulary or len(acro) < 2:
                continue
            if acro not in seen_acronym_used:
                seen_acronym_used.add(acro)
                if acro not in seen_acronym_expanded:
                    add(
                        StyleIssueKind.UNDEFINED_ACRONYM,
                        f"Acronym \"{acro}\" is used before (or without) being expanded.",
                        f"Spell it out at first use, e.g. \"Full Term ({acro})\".",
                        span.location,
                        "IEEE style expects every acronym to be defined in full the first time it appears.",
                    )

        for canon, alt in TERMINOLOGY_PAIRS:
            forms = terminology_forms_seen.setdefault(canon, set())
            if re.search(rf"\b{re.escape(canon)}\b", text, re.IGNORECASE):
                forms.add(canon)
            if re.search(rf"\b{re.escape(alt)}\b", text, re.IGNORECASE):
                forms.add(alt)
            if len(forms) == 2:
                add(
                    StyleIssueKind.INCONSISTENT_TERMINOLOGY,
                    f"Both \"{canon}\" and \"{alt}\" are used in this document.",
                    f"Pick one spelling (\"{canon}\" or \"{alt}\") and use it throughout.",
                    span.location,
                    "Inconsistent spelling of the same term reads as careless and can confuse an index/search of the text.",
                )
                terminology_forms_seen[canon] = {"__flagged__"}  # stop re-flagging this pair

        for sentence in split_sentences(text):
            word_count = len(sentence.split())
            if word_count > LONG_SENTENCE_WORDS:
                add(
                    StyleIssueKind.LONG_SENTENCE,
                    f"Sentence is {word_count} words long.",
                    "Consider splitting this into two sentences, or removing subordinate clauses.",
                    span.location,
                    f"Sentences over ~{LONG_SENTENCE_WORDS} words are harder to follow, especially for non-native readers.",
                )

            if PASSIVE_RE.search(sentence):
                add(
                    StyleIssueKind.PASSIVE_VOICE,
                    "Sentence uses passive voice.",
                    "Consider an active-voice rewrite if it makes the actor clearer (passive voice is not always wrong in methods sections).",
                    span.location,
                    "Heavy passive voice can obscure who performed an action; occasional use (esp. in Methods) is normal.",
                )

            for vw in VAGUE_WORDS:
                if re.search(rf"\b{re.escape(vw)}\b", sentence, re.IGNORECASE):
                    add(
                        StyleIssueKind.VAGUE_WORD,
                        f"Vague word \"{vw}\" used.",
                        "Replace with a specific quantity, example, or more precise term.",
                        span.location,
                        "Vague quantifiers weaken a technical claim's precision.",
                    )
                    break

            for hw in HEDGING_WORDS:
                if re.search(re.escape(hw), sentence, re.IGNORECASE):
                    add(
                        StyleIssueKind.HEDGING,
                        f"Hedging phrase \"{hw}\" used.",
                        "State the claim directly if you have evidence for it, or cite the source of the uncertainty.",
                        span.location,
                        "Occasional hedging is normal in academic writing, but excessive hedging weakens your argument.",
                    )
                    break

            words = re.findall(r"[A-Za-z']+", sentence.lower())
            for i in range(len(words) - 1):
                if words[i] == words[i + 1] and len(words[i]) > 2:
                    add(
                        StyleIssueKind.REPEATED_WORD,
                        f'Repeated word: "{words[i]} {words[i]}".',
                        "Likely a typo - remove the duplicate.",
                        span.location,
                        "Immediate word repetition is almost always an editing slip.",
                    )
                    break

            if VAGUE_REF_RE.match(sentence.strip()):
                add(
                    StyleIssueKind.VAGUE_REFERENCE,
                    f'Sentence opens with a vague "{sentence.split()[0]}" with no clear antecedent: "{sentence[:70]}..."',
                    "Replace with the specific noun it refers to, e.g. \"This result shows...\" instead of \"This shows...\".",
                    span.location,
                    "A pronoun at the start of a sentence can refer to the wrong thing if the previous sentence described several ideas.",
                )

    return issues
