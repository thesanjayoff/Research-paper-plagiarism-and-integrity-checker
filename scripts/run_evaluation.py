#!/usr/bin/env python
"""Runs Nermai's evaluation harness end to end and writes EVALUATION_RESULTS.md.

This is a small, fast, honestly-labelled stand-in for the much larger
benchmarks described in the project README's "Evaluation" section (200
papers, 500 references, etc.) - it runs entirely against the bundled demo
corpus plus a few live Crossref lookups, so it finishes in well under a
minute and needs no extra downloads. Point --index-path at a larger built
index to get numbers closer to the full-scale design.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nermai.config import DEMO_CORPUS_DIR, INDEX_DIR
from nermai.eval.benchmark import run_false_positive_check, run_synthetic_benchmark
from nermai.eval.hidden_eval import run_hidden_content_benchmark
from nermai.eval.reference_eval import run_reference_benchmark, summarize
from nermai.fingerprint.index import InvertedIndex

HONEST_PARAGRAPHS = [
    ("honest_1", "This project's own benchmark harness was written from scratch for this evaluation and "
                 "describes a character-span scoring method rather than reusing a third-party implementation."),
    ("honest_2", "A small local sensor prototype built for an unrelated class project logged temperature "
                 "readings once per minute over a two week period using an inexpensive microcontroller board."),
    ("honest_3", "None of the sentences in this short paragraph were copied from anywhere; they exist only "
                 "to measure how often an honestly written passage gets flagged by mistake."),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-path", default=str(INDEX_DIR / "main.sqlite"))
    parser.add_argument("--drafts-per-level", type=int, default=3)
    parser.add_argument("--no-semantic", action="store_true")
    parser.add_argument("--no-reference-check", action="store_true", help="Skip the live Crossref reference test (needs network).")
    parser.add_argument("--output", default=str(Path(__file__).resolve().parents[1] / "EVALUATION_RESULTS.md"))
    args = parser.parse_args()

    if not Path(args.index_path).exists():
        print(f"No index at {args.index_path}. Run `python scripts/build_demo_index.py` first.")
        raise SystemExit(1)

    index = InvertedIndex(args.index_path)
    import json

    manifest = json.loads((DEMO_CORPUS_DIR / "manifest.json").read_text(encoding="utf-8"))
    source_pool = [
        (entry["id"], (DEMO_CORPUS_DIR / entry["file"]).read_text(encoding="utf-8"))
        for entry in manifest["documents"]
    ]

    print("Running synthetic obfuscation-level benchmark...")
    synth_results = run_synthetic_benchmark(
        index, source_pool, drafts_per_level=args.drafts_per_level, use_semantic=not args.no_semantic
    )

    print("Running false-positive check on honest documents...")
    fp_results = run_false_positive_check(index, HONEST_PARAGRAPHS, use_semantic=not args.no_semantic)

    ref_results, ref_summary = [], {}
    if not args.no_reference_check:
        print("Running reference-verification benchmark (live Crossref lookups)...")
        try:
            ref_results = run_reference_benchmark()
            ref_summary = summarize(ref_results)
        except Exception as exc:
            print(f"  skipped: {exc}")

    print("Running hidden-content detection benchmark...")
    hidden_results = run_hidden_content_benchmark()

    index_stats = index.stats()
    index.close()

    lines = [
        "# Nermai evaluation results",
        "",
        f"Index used: `{args.index_path}` - {index_stats['sources']} source document(s), "
        f"{index_stats['spans']} indexed passages, by collection: {index_stats['by_collection']}.",
        "",
        "**Scale note:** this is a small, fast harness run against the bundled demo corpus, not the "
        "200-paper / 500-reference benchmarks described in the README's full evaluation design. "
        "Numbers here demonstrate the harness works and give a rough signal, not a publishable result.",
        "",
        "## 1. Synthetic obfuscation-level benchmark (lexical + semantic matching)",
        "",
        "| Obfuscation level | Precision | Recall | F1 | Granularity | Plagdet | Ground truth | Detected cases |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for level, m in synth_results.items():
        lines.append(
            f"| {level} | {m.precision:.2f} | {m.recall:.2f} | {m.f1:.2f} | {m.granularity:.2f} | "
            f"{m.plagdet:.2f} | {m.num_ground_truth} | {m.num_detected_cases} |"
        )
    lines += [
        "", "Precision/recall/granularity/plagdet follow the PAN plagiarism-detection shared tasks' "
        "character-span definitions (reimplemented in `nermai/eval/metrics.py`).", "",
        "## 2. False-positive check on honestly-written documents", "",
        "| Document | Words | Flagged words | Flagged ratio | Non-common-phrase matches |",
        "|---|---|---|---|---|",
    ]
    for r in fp_results:
        lines.append(f"| {r.document_label} | {r.word_count} | {r.flagged_words} | {r.flagged_ratio:.1%} | {r.match_count} |")

    lines += ["", "## 3. Reference verification (live Crossref/OpenAlex lookups)", ""]
    if ref_summary:
        lines += ["| Category | Correct | Total | Accuracy |", "|---|---|---|---|"]
        for cat, s in ref_summary.items():
            lines.append(f"| {cat} | {s['correct']} | {s['total']} | {s['correct']/s['total']:.0%} |")
        lines.append("")
        lines.append("<details><summary>Per-reference detail</summary>\n")
        for r in ref_results:
            mark = "OK" if r.correct else "MISS"
            lines.append(f"- [{mark}] ({r.category}) \"{r.title[:60]}\" - expected `{r.expected}`, got `{r.actual}`")
        lines.append("\n</details>")
    else:
        lines.append("_Skipped (no network, or run with `--no-reference-check` omitted to enable)._")

    lines += ["", "## 4. Hidden-content detection", "", "| Document | Expected | Found | All expected detected? | False alarms |", "|---|---|---|---|---|"]
    for r in hidden_results:
        lines.append(
            f"| {r.label} | {', '.join(sorted(r.expected_kinds)) or '(none)'} | "
            f"{', '.join(sorted(r.found_kinds)) or '(none)'} | {'yes' if r.detected_all_expected else 'no'} | {r.false_alarms} |"
        )

    Path(args.output).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nWrote {args.output}")


if __name__ == "__main__":
    main()
