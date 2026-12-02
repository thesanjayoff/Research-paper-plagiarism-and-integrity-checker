"""Readability and flow: paragraph length, weak topic sentences, section
balance, and a nudge toward transition words when a whole section has none.
"""
from __future__ import annotations

from collections import defaultdict

from nermai.models import ParsedDocument, SectionType, StyleIssue, StyleIssueKind, new_id
from nermai.normalize import split_sentences

LONG_PARAGRAPH_WORDS = 250
SHORT_TOPIC_SENTENCE_WORDS = 5
TRANSITION_WORDS = [
    "however", "in contrast", "therefore", "moreover", "furthermore", "additionally",
    "as a result", "consequently", "nevertheless", "in addition", "on the other hand",
    "similarly", "in particular", "specifically", "thus", "hence",
]


def _issue(message, suggestion, location, explanation) -> StyleIssue:
    return StyleIssue(new_id("issue"), StyleIssueKind.READABILITY, message, suggestion, location, explanation)


def check_readability(doc: ParsedDocument) -> list[StyleIssue]:
    issues: list[StyleIssue] = []
    body_spans = [s for s in doc.spans if s.section == SectionType.BODY]

    section_word_counts: dict[str, int] = defaultdict(int)
    section_paragraphs: dict[str, list] = defaultdict(list)

    for span in body_spans:
        word_count = len(span.text.split())
        top_heading = span.heading_path[0] if span.heading_path else "(no heading)"
        section_word_counts[top_heading] += word_count
        section_paragraphs[top_heading].append(span)

        if word_count > LONG_PARAGRAPH_WORDS:
            issues.append(_issue(
                f"Paragraph is {word_count} words long.",
                "Consider splitting into two paragraphs around a natural topic break.",
                span.location,
                f"Paragraphs over ~{LONG_PARAGRAPH_WORDS} words are harder to follow.",
            ))

        sentences = split_sentences(span.text)
        if sentences and len(sentences[0].split()) <= SHORT_TOPIC_SENTENCE_WORDS and len(sentences) > 1:
            issues.append(_issue(
                f'Paragraph opens with a short sentence ("{sentences[0]}") that may not state the paragraph\'s main point.',
                "Consider leading with a sentence that states the paragraph's main claim.",
                span.location,
                "A clear topic sentence helps readers predict what the paragraph covers.",
            ))

    total_words = sum(section_word_counts.values()) or 1
    for heading, count in section_word_counts.items():
        ratio = count / total_words
        if len(section_word_counts) >= 3 and ratio > 0.5:
            loc = section_paragraphs[heading][0].location if section_paragraphs[heading] else None
            issues.append(_issue(
                f'Section "{heading}" is {ratio:.0%} of the body text - unusually large relative to the rest.',
                "Consider moving some detail to an appendix, or expanding the other sections.",
                loc,
                "Very uneven section balance can signal missing content elsewhere (e.g. a thin related-work or evaluation section).",
            ))

    for heading, paras in section_paragraphs.items():
        if len(paras) >= 4:
            has_transition = any(
                any(p.text.lower().strip().startswith(tw) for tw in TRANSITION_WORDS) for p in paras[1:]
            )
            if not has_transition:
                issues.append(_issue(
                    f'Section "{heading}" has {len(paras)} paragraphs with no transition words between them.',
                    "Consider adding a transition (e.g. \"However,\", \"As a result,\") where one paragraph's "
                    "point follows from or contrasts with the previous one.",
                    paras[0].location,
                    "Transition words help a reader follow the logical relationship between paragraphs.",
                ))

    return issues
