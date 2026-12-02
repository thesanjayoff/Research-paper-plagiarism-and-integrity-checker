"""'My References' and 'My Earlier Papers' folders: PDFs/DOCX/LaTeX/text
files the writer has legitimate access to, indexed locally and never sent
anywhere. These are added to the *same local* SQLite index as the open
corpus plugins (everything here already never leaves the machine), but
tagged with a distinct collection so matches against them are classified
as OWN_REFERENCE_OVERLAP / SELF_OVERLAP rather than external plagiarism
(see classify.py) - and so they can be excluded or included deliberately,
never silently merged into a "shared" index of any kind.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from nermai.fingerprint.index import InvertedIndex
from nermai.models import new_id
from nermai.normalize import tokenize
from nermai.parsing.sandbox import parse_file_sandboxed
from nermai.parsing.base import ParseError

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".tex", ".ltx", ".txt", ".md"}

MY_REFERENCES_COLLECTION = "my_references"
MY_EARLIER_PAPERS_COLLECTION = "my_earlier_papers"


def index_local_folder(
    folder: Path,
    index: InvertedIndex,
    collection: str,
    progress: Optional[callable] = None,
) -> dict:
    folder = Path(folder)
    added, skipped, failed = 0, 0, 0
    if not folder.exists():
        return {"added": 0, "skipped": 0, "failed": 0, "reason": f"{folder} does not exist"}

    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        source_id = f"{collection}:{path.relative_to(folder)}"
        if index.get_source(source_id):
            skipped += 1
            continue
        try:
            doc = parse_file_sandboxed(str(path))
        except ParseError as exc:
            failed += 1
            if progress:
                progress(f"[{collection}] could not parse {path.name}: {exc}")
            continue

        spans = []
        for span in doc.body_spans():
            tokens = tokenize(span.text)
            if not tokens:
                continue
            spans.append((
                new_id("span"), span.text, tokens, span.section.value,
                {"file_path": str(path), "page": span.location.page, "line": span.location.line},
            ))
        if not spans:
            failed += 1
            continue

        index.add_source(
            source_id, doc.title or path.stem, collection, url=str(path),
            licence="Private - local only, never redistributed",
        )
        index.add_document(source_id, spans)
        added += 1
        if progress:
            progress(f"[{collection}] indexed {path.name} ({added} so far)")

    return {"added": added, "skipped": skipped, "failed": failed}
