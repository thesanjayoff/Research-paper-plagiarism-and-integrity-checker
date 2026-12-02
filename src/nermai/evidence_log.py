"""Authorship evidence log: a local, timestamped, git-backed version
history of a manuscript, with diffs, notes, attached source files, and
reading lists the writer chooses to attach. Exports a tamper-evident
(HMAC-signed, locally verifiable) bundle a writer can use to demonstrate
how their text developed, if a similarity report is ever questioned.

This is *not* a trusted third-party timestamp authority - the signature
only proves the bundle was not altered after export using the key stored
in this workspace, which is an honest, useful, but weaker guarantee than
a notarized timestamp. That limitation is stated in the exported bundle
itself, not just in this comment.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import subprocess
import datetime
from pathlib import Path

from nermai.config import EVIDENCE_LOG_DIR


class GitNotAvailable(RuntimeError):
    pass


def _run_git(repo_dir: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args], cwd=str(repo_dir), capture_output=True, text=True, check=False,
        )
    except FileNotFoundError as exc:
        raise GitNotAvailable("git is not installed or not on PATH - the evidence log needs it.") from exc
    if result.returncode != 0 and "nothing to commit" not in result.stdout:
        # Non-fatal for several plumbing commands (e.g. log on an empty repo); caller decides.
        pass
    return result.stdout.strip()


class EvidenceLog:
    def __init__(self, manuscript_id: str):
        self.manuscript_id = manuscript_id
        self.repo_dir = EVIDENCE_LOG_DIR / manuscript_id
        self.sources_dir = self.repo_dir / "sources"
        self.reading_list_dir = self.repo_dir / "reading_list"
        self._ensure_repo()

    def _ensure_repo(self) -> None:
        self.repo_dir.mkdir(parents=True, exist_ok=True)
        self.sources_dir.mkdir(exist_ok=True)
        self.reading_list_dir.mkdir(exist_ok=True)
        if not (self.repo_dir / ".git").exists():
            _run_git(self.repo_dir, "init", "-q")
            _run_git(self.repo_dir, "config", "user.email", "nermai@localhost")
            _run_git(self.repo_dir, "config", "user.name", "Nermai Evidence Log")

    def _commit(self, message: str) -> str:
        _run_git(self.repo_dir, "add", "-A")
        _run_git(self.repo_dir, "commit", "-q", "-m", message, "--allow-empty")
        return _run_git(self.repo_dir, "rev-parse", "HEAD")

    def commit_version(self, source_file: str | Path, note: str = "") -> str:
        source_file = Path(source_file)
        dest = self.repo_dir / ("manuscript" + source_file.suffix)
        dest.write_bytes(source_file.read_bytes())
        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        message = f"version @ {ts}" + (f": {note}" if note else "")
        return self._commit(message)

    def attach_note(self, text: str) -> str:
        notes_path = self.repo_dir / "notes.md"
        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        existing = notes_path.read_text(encoding="utf-8") if notes_path.exists() else ""
        notes_path.write_text(existing + f"\n\n## {ts}\n{text}\n", encoding="utf-8")
        return self._commit(f"note @ {ts}")

    def attach_source_file(self, path: str | Path) -> str:
        path = Path(path)
        dest = self.sources_dir / path.name
        dest.write_bytes(path.read_bytes())
        return self._commit(f"attached source file: {path.name}")

    def attach_reading_list_entry(self, citation_text: str) -> str:
        list_path = self.reading_list_dir / "reading_list.md"
        existing = list_path.read_text(encoding="utf-8") if list_path.exists() else "# Reading list\n"
        list_path.write_text(existing + f"- {citation_text}\n", encoding="utf-8")
        return self._commit("reading list updated")

    def log(self) -> list[dict]:
        raw = _run_git(self.repo_dir, "log", "--pretty=format:%H|%aI|%s")
        if not raw:
            return []
        out = []
        for line in raw.splitlines():
            h, ts, msg = line.split("|", 2)
            out.append({"commit": h, "timestamp": ts, "message": msg})
        return out

    def diff(self, commit_a: str, commit_b: str = "HEAD") -> str:
        return _run_git(self.repo_dir, "diff", commit_a, commit_b)

    # ------------------------------------------------------------------
    def _secret_key(self) -> bytes:
        key_path = self.repo_dir / ".evidence_key"
        if key_path.exists():
            return key_path.read_bytes()
        key = secrets.token_bytes(32)
        key_path.write_bytes(key)
        return key

    def export_signed_bundle(self, output_path: str | Path) -> Path:
        output_path = Path(output_path)
        history = self.log()
        file_hashes = {}
        for f in self.repo_dir.rglob("*"):
            if f.is_file() and ".git" not in f.parts and f.name != ".evidence_key":
                file_hashes[str(f.relative_to(self.repo_dir))] = hashlib.sha256(f.read_bytes()).hexdigest()

        bundle = {
            "manuscript_id": self.manuscript_id,
            "exported_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "commit_history": history,
            "file_sha256": file_hashes,
            "limitation": (
                "This signature proves the bundle below was not altered after export using a key stored "
                "only on this machine. It is NOT a trusted third-party timestamp - it cannot by itself "
                "prove *when* the underlying commits were made to someone who does not trust this machine's clock."
            ),
        }
        payload = json.dumps(bundle, sort_keys=True).encode("utf-8")
        signature = hmac.new(self._secret_key(), payload, hashlib.sha256).hexdigest()
        bundle["hmac_sha256_signature"] = signature

        output_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        return output_path

    def verify_signed_bundle(self, bundle_path: str | Path) -> bool:
        data = json.loads(Path(bundle_path).read_text(encoding="utf-8"))
        signature = data.pop("hmac_sha256_signature", None)
        payload = json.dumps(data, sort_keys=True).encode("utf-8")
        expected = hmac.new(self._secret_key(), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature or "", expected)
