#!/usr/bin/env python
"""Builds the local index from the bundled demo corpus (always offline).
This is what gives Nermai something real to check against out of the box.

Usage:
    python scripts/build_demo_index.py [--index-path PATH]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nermai.config import INDEX_DIR, ensure_workspace
from nermai.corpus import build_index_from_plugin, get_plugin
from nermai.corpus.base import ResumeState
from nermai.fingerprint.index import InvertedIndex


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-path", default=str(INDEX_DIR / "main.sqlite"))
    args = parser.parse_args()

    ensure_workspace()
    index = InvertedIndex(args.index_path)
    plugin = get_plugin("demo_corpus")
    resume_path = Path(args.index_path).with_suffix(".demo_corpus.resume.json")
    resume = ResumeState(resume_path)

    def progress(msg: str) -> None:
        print(msg)

    stats = build_index_from_plugin(plugin, index, resume, limit=1000, progress=progress)
    print(f"Added {stats['added']} documents, skipped {stats['skipped']} already indexed.")
    print(index.stats())
    index.close()


if __name__ == "__main__":
    main()
