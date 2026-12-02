"""Overleaf-friendly project upload: Overleaf's "Download as zip" export is
a folder of .tex/.bib/figure files with no single fixed entry point, so a
plain .zip upload needs to be extracted and its main .tex file located
before the usual LaTeX parser (which already resolves \\input/\\include
across multiple files) can run on it at all.

Guards against zip bombs: a cap on entry count and on total extracted size,
checked from each entry's declared size *before* extracting it, plus a
path-traversal guard (reject any entry that would land outside dest_dir).
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

MAX_ZIP_ENTRIES = 2000
MAX_TOTAL_EXTRACTED_BYTES = 200_000_000  # 200 MB
DOCUMENTCLASS_RE = re.compile(r"\\documentclass")


class OverleafProjectError(Exception):
    pass


def _safe_member_path(dest_dir: Path, member_name: str) -> Path:
    target = (dest_dir / member_name).resolve()
    if not str(target).startswith(str(dest_dir.resolve())):
        raise OverleafProjectError(f"Zip entry escapes the project directory: {member_name}")
    return target


def extract_overleaf_project(zip_path: str | Path, dest_dir: str | Path) -> Path:
    """Safely extracts an Overleaf-style project zip into dest_dir and
    returns the path to its detected main .tex file."""
    zip_path = Path(zip_path)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise OverleafProjectError(f"Project zip has too many files ({len(infos)} > {MAX_ZIP_ENTRIES}).")

        total_size = sum(info.file_size for info in infos)
        if total_size > MAX_TOTAL_EXTRACTED_BYTES:
            raise OverleafProjectError(
                f"Project zip would extract to {total_size / 1e6:.0f} MB, "
                f"over the {MAX_TOTAL_EXTRACTED_BYTES / 1e6:.0f} MB limit."
            )

        for info in infos:
            if info.is_dir():
                continue
            target = _safe_member_path(dest_dir, info.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as dst:
                dst.write(src.read())

    return find_main_tex_file(dest_dir)


def find_main_tex_file(project_dir: Path) -> Path:
    tex_files = sorted(project_dir.rglob("*.tex"))
    if not tex_files:
        raise OverleafProjectError("No .tex file found in this project.")

    by_name = [f for f in tex_files if f.name.lower() == "main.tex"]
    if by_name:
        return by_name[0]

    for f in tex_files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if DOCUMENTCLASS_RE.search(text):
            return f

    return tex_files[0]
