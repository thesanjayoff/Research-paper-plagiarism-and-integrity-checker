"""Local-only persistence for the web app: uploaded manuscripts and their
reports live under workspace/, as plain JSON - no database server, no
telemetry, nothing leaves the machine. Reports are kept as plain dicts
(not re-instantiated dataclasses) since the web layer only ever needs to
read/patch JSON, never re-run analysis on a loaded report.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, Optional

from nermai.config import MANUSCRIPTS_DIR, REPORTS_DIR, ensure_workspace

REGISTRY_PATH = None  # set lazily to respect NERMAI_HOME overrides at import time in tests

# report_id always comes from models.new_id("report") (see models.py), but several of these
# functions are reached from a web route where it's taken straight from the URL path - so it
# must be validated against that exact shape before it's ever joined into a filesystem path,
# or a value like "..\\..\\..\\Windows\\win.ini" could read/write outside the workspace on
# Windows (backslash is a path separator to pathlib even though it's not a URL separator).
_REPORT_ID_RE = re.compile(r"^report_[0-9a-f]{12}$")


def _is_valid_report_id(report_id: str) -> bool:
    return bool(_REPORT_ID_RE.match(report_id))


def _registry_path() -> Path:
    return REPORTS_DIR / "registry.json"


def _load_registry() -> dict:
    path = _registry_path()
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _save_registry(reg: dict) -> None:
    ensure_workspace()
    _registry_path().write_text(json.dumps(reg, indent=2), encoding="utf-8")


def save_manuscript(report_id: str, src_path: Path, filename: str) -> Path:
    if not _is_valid_report_id(report_id):
        raise ValueError(f"Invalid report_id: {report_id!r}")
    ensure_workspace()
    dest_dir = MANUSCRIPTS_DIR / report_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    # filename comes from the uploaded file's own name (attacker-controlled) - keep only the
    # bare name, never any directory component, so it can't write outside dest_dir.
    safe_name = Path(filename).name or "upload"
    dest = dest_dir / safe_name
    shutil.copy(str(src_path), str(dest))
    return dest


def save_report(report_id: str, report_dict: dict[str, Any], manuscript_path: Optional[Path] = None) -> None:
    if not _is_valid_report_id(report_id):
        raise ValueError(f"Invalid report_id: {report_id!r}")
    ensure_workspace()
    (REPORTS_DIR / f"{report_id}.json").write_text(json.dumps(report_dict, indent=2), encoding="utf-8")
    reg = _load_registry()
    reg[report_id] = {
        "doc_title": report_dict.get("doc_title"),
        "source_path": report_dict.get("source_path"),
        "generated_at": report_dict.get("generated_at"),
        "manuscript_path": str(manuscript_path) if manuscript_path else None,
    }
    _save_registry(reg)


def load_report(report_id: str) -> Optional[dict]:
    if not _is_valid_report_id(report_id):
        return None
    path = REPORTS_DIR / f"{report_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def list_reports() -> list[dict]:
    reg = _load_registry()
    return [{"report_id": rid, **meta} for rid, meta in sorted(reg.items(), key=lambda kv: kv[1].get("generated_at", ""), reverse=True)]


def delete_report(report_id: str) -> bool:
    if not _is_valid_report_id(report_id):
        return False
    reg = _load_registry()
    existed = report_id in reg
    manuscript_dir = MANUSCRIPTS_DIR / report_id
    if manuscript_dir.exists():
        shutil.rmtree(manuscript_dir, ignore_errors=True)
    report_path = REPORTS_DIR / f"{report_id}.json"
    if report_path.exists():
        report_path.unlink()
    reg.pop(report_id, None)
    _save_registry(reg)
    return existed
