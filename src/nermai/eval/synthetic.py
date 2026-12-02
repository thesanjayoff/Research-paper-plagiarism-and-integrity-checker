"""Synthetic benchmark generation: build test drafts with controlled text
reuse from the indexed corpus at several obfuscation levels, with recorded
ground-truth spans, so detection quality can be measured per level.

Honesty note: "human_paraphrase" and "back_translation" are *approximated*
here with heavier automatic word substitution/reordering, not a real human
rewrite or a real machine-translation round trip - we say so wherever
these levels are reported, since claiming otherwise would overstate what
this harness actually measures. Real cross-language reuse is not generated
here at all (see the cross-language note in the README).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

SYNONYMS = {
    "uses": ["employs", "utilizes", "relies on"], "use": ["employ", "utilize"],
    "shows": ["demonstrates", "indicates", "reveals"], "show": ["demonstrate", "indicate"],
    "large": ["sizable", "substantial", "big"], "small": ["minor", "limited", "modest"],
    "important": ["significant", "notable", "key"], "method": ["approach", "technique"],
    "methods": ["approaches", "techniques"], "fast": ["quick", "rapid"], "slow": ["gradual", "sluggish"],
    "increase": ["rise", "grow", "boost"], "decrease": ["reduce", "lower", "drop"],
    "because": ["since", "as"], "however": ["nevertheless", "yet", "still"],
    "therefore": ["thus", "hence", "as a result"], "often": ["frequently", "commonly"],
    "many": ["numerous", "a number of"], "different": ["distinct", "varying"],
    "problem": ["issue", "challenge"], "result": ["outcome", "finding"],
    "results": ["outcomes", "findings"], "system": ["platform", "framework"],
    "node": ["unit", "element"], "nodes": ["units", "elements"], "data": ["information"],
    "model": ["approach", "scheme"], "models": ["approaches", "schemes"],
    "network": ["system"], "performance": ["effectiveness", "efficiency"],
    "require": ["need", "demand"], "requires": ["needs", "demands"],
    "allow": ["permit", "enable"], "allows": ["permits", "enables"],
    "reduce": ["lower", "cut down"], "reduces": ["lowers", "cuts down"],
}

OBFUSCATION_LEVELS = [
    "verbatim", "light_edits", "word_substitution", "sentence_reordering",
    "patchwriting", "human_paraphrase", "back_translation",
]


@dataclass
class GroundTruthSpan:
    source_id: str
    source_text: str
    draft_text: str
    obfuscation_level: str
    draft_char_start: int
    draft_char_end: int


@dataclass
class SyntheticDraft:
    draft_id: str
    text: str
    ground_truth: list[GroundTruthSpan] = field(default_factory=list)


def _substitute_words(text: str, fraction: float, rng: random.Random) -> str:
    words = text.split()
    out = []
    for w in words:
        bare = w.strip(".,;:\"'()").lower()
        if bare in SYNONYMS and rng.random() < fraction:
            repl = rng.choice(SYNONYMS[bare])
            if w[0].isupper():
                repl = repl[0].upper() + repl[1:]
            trailing = w[len(bare):] if w.lower().endswith(bare) else ""
            out.append(repl + trailing)
        else:
            out.append(w)
    return " ".join(out)


def _reorder_sentences(text: str, rng: random.Random) -> str:
    from nermai.normalize import split_sentences

    sentences = split_sentences(text)
    if len(sentences) < 2:
        return text
    rng.shuffle(sentences)
    return " ".join(sentences)


def _light_edit(text: str, rng: random.Random) -> str:
    text = _substitute_words(text, fraction=0.12, rng=rng)
    words = text.split()
    if len(words) > 6:
        drop_idx = rng.randrange(len(words))
        filler = rng.choice(["in practice,", "notably,", "overall,"])
        if rng.random() < 0.5:
            words.insert(drop_idx, filler)
    return " ".join(words)


def _apply_obfuscation(source_text: str, level: str, rng: random.Random, other_source_texts: list[str] | None = None) -> str:
    if level == "verbatim":
        return source_text
    if level == "light_edits":
        return _light_edit(source_text, rng)
    if level == "word_substitution":
        return _substitute_words(source_text, fraction=0.45, rng=rng)
    if level == "sentence_reordering":
        return _reorder_sentences(source_text, rng)
    if level == "patchwriting":
        if other_source_texts:
            from nermai.normalize import split_sentences

            own = split_sentences(source_text)
            other = split_sentences(rng.choice(other_source_texts))
            mixed = []
            for i in range(max(len(own), len(other))):
                if i < len(own):
                    mixed.append(_substitute_words(own[i], 0.2, rng))
                if i < len(other) and rng.random() < 0.4:
                    mixed.append(_substitute_words(other[i], 0.2, rng))
            return " ".join(mixed)
        return _substitute_words(source_text, 0.3, rng)
    if level == "human_paraphrase":
        # Approximation only - see module docstring.
        return _reorder_sentences(_substitute_words(source_text, fraction=0.55, rng=rng), rng)
    if level == "back_translation":
        # Approximation only - see module docstring. Simulates the lossy, slightly
        # unnatural phrasing back-translation tends to produce, via heavier substitution.
        return _substitute_words(source_text, fraction=0.65, rng=rng)
    raise ValueError(f"Unknown obfuscation level: {level}")


FILLER_PARAGRAPHS = [
    "This section introduces background material that is original to this draft and not copied from any source. "
    "It exists purely to surround the reused passages with ordinary writing, as a real paper would have.",
    "The remainder of this discussion reflects the writer's own framing of the problem, included here only to "
    "give the synthetic draft realistic structure around the planted passages.",
]


def build_synthetic_draft(
    draft_id: str,
    source_documents: list[tuple[str, str]],  # (source_id, full_text)
    levels: list[str],
    seed: int = 0,
) -> SyntheticDraft:
    """Builds one draft containing one planted, obfuscated passage per requested level,
    separated by original filler text, with recorded ground-truth character spans."""
    rng = random.Random(seed)
    from nermai.normalize import split_sentences

    parts: list[str] = []
    ground_truth: list[GroundTruthSpan] = []
    cursor = 0

    def append(text: str) -> int:
        nonlocal cursor
        start = cursor
        parts.append(text)
        cursor += len(text) + 2  # matches "\n\n".join spacing below
        return start

    append(rng.choice(FILLER_PARAGRAPHS))

    all_texts = [t for _, t in source_documents]
    for i, level in enumerate(levels):
        source_id, source_text = source_documents[i % len(source_documents)]
        sentences = split_sentences(source_text)
        if len(sentences) < 2:
            continue
        span_len = min(4, len(sentences))
        start_idx = rng.randrange(0, max(1, len(sentences) - span_len + 1))
        chosen = " ".join(sentences[start_idx : start_idx + span_len])

        others = [t for sid, t in source_documents if sid != source_id]
        obfuscated = _apply_obfuscation(chosen, level, rng, other_source_texts=others)

        start = append(obfuscated)
        ground_truth.append(GroundTruthSpan(
            source_id=source_id, source_text=chosen, draft_text=obfuscated,
            obfuscation_level=level, draft_char_start=start, draft_char_end=start + len(obfuscated),
        ))
        append(rng.choice(FILLER_PARAGRAPHS))

    full_text = "\n\n".join(parts)
    return SyntheticDraft(draft_id=draft_id, text=full_text, ground_truth=ground_truth)
