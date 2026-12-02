"""Reconstructs just enough of models.Report from a persisted JSON dict to
reuse report/export.py's render_html()/write_pdf()/build_checklist(),
without a full dataclass round-trip. JSON stores enum fields as plain
strings (see models.JSONEncoder), so _EnumLike adds back the `.value`
attribute those export functions expect, while still behaving like the
original string everywhere else (comparisons, f-strings, etc).
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Optional


class _EnumLike(str):
    @property
    def value(self) -> str:
        return str(self)


def _enum_or_none(v: Optional[str]) -> Optional[_EnumLike]:
    return _EnumLike(v) if v is not None else None


def dict_to_report(d: dict[str, Any]) -> SimpleNamespace:
    matches = [
        SimpleNamespace(
            match_id=m["match_id"],
            draft_text=m["draft_text"],
            similarity=m["similarity"],
            match_type=_enum_or_none(m.get("match_type")),
            user_override=_enum_or_none(m.get("user_override")),
            rationale=m["rationale"],
            source=SimpleNamespace(**m["source"]),
        )
        for m in d.get("matches", [])
    ]

    references = [
        SimpleNamespace(
            order_in_list=r["order_in_list"],
            title=r.get("title"),
            raw_text=r["raw_text"],
            verification=_enum_or_none(r.get("verification")),
            ieee_style_diffs=r.get("ieee_style_diffs", []),
        )
        for r in d.get("references", [])
    ]

    hidden_findings = [
        SimpleNamespace(
            kind=_enum_or_none(f.get("kind")),
            description=f["description"],
            location=SimpleNamespace(**f["location"]),
        )
        for f in d.get("hidden_findings", [])
    ]

    style_issues = [
        SimpleNamespace(kind=_enum_or_none(s.get("kind")), message=s["message"], suggestion=s.get("suggestion"))
        for s in d.get("style_issues", [])
    ]

    overview = SimpleNamespace(**d["overview"])

    return SimpleNamespace(
        doc_title=d.get("doc_title"),
        source_path=d.get("source_path"),
        parser=d.get("parser"),
        generated_at=d.get("generated_at"),
        interpretation_note=d.get("interpretation_note", ""),
        privacy_note=d.get("privacy_note", ""),
        cannot_see=d.get("cannot_see", []),
        overview=overview,
        matches=matches,
        references=references,
        hidden_findings=hidden_findings,
        style_issues=style_issues,
    )
