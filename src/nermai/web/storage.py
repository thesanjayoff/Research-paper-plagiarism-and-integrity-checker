"""Local-only persistence for the web app: uploaded manuscripts and their
reports live under workspace/, as plain JSON - no database server, no
telemetry, nothing leaves the machine. Reports are kept as plain dicts
(not re-instantiated dataclasses) since the web layer only ever needs to
read/patch JSON, never re-run analysis on a loaded report.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Optional

from nermai.config import MANUSCRIPTS_DIR, REPORTS_DIR, ensure_workspace

REGISTRY_PATH = None  # set lazily to respect NERMAI_HOME overrides at import time in tests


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
    ensure_workspace()
    dest_dir = MANUSCRIPTS_DIR / report_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / filename
    shutil.copy(str(src_path), str(dest))
    return dest


def save_report(report_id: str, report_dict: dict[str, Any], manuscript_path: Optional[Path] = None) -> None:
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
    path = REPORTS_DIR / f"{report_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def list_reports() -> list[dict]:
    reg = _load_registry()
    return [{"report_id": rid, **meta} for rid, meta in sorted(reg.items(), key=lambda kv: kv[1].get("generated_at", ""), reverse=True)]


def delete_report(report_id: str) -> bool:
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
