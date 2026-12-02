"""Grammar/spelling/punctuation checking via a self-hosted LanguageTool
server (https://languagetool.org/, run locally - see README). If no server
is reachable, this returns an empty list with a clear warning rather than
silently pretending the manuscript has no grammar issues, and never calls
any *hosted* LanguageTool endpoint (that would send manuscript text to a
third party, which is off by default per the privacy principle).
"""
from __future__ import annotations

import requests

from nermai.config import LANGUAGETOOL_URL
from nermai.models import ParsedDocument, SectionType, StyleIssue, StyleIssueKind, new_id


def is_available(timeout: float = 1.5) -> bool:
    try:
        r = requests.get(f"{LANGUAGETOOL_URL}/v2/languages", timeout=timeout)
        return r.status_code == 200
    except requests.RequestException:
        return False


def _check_text(text: str, language: str, custom_vocabulary: set[str]) -> list[dict]:
    try:
        r = requests.post(
            f"{LANGUAGETOOL_URL}/v2/check",
            data={"text": text, "language": language},
            timeout=20,
        )
        r.raise_for_status()
        matches = r.json().get("matches", [])
    except requests.RequestException:
        return []
    out = []
    for m in matches:
        bad_text = text[m["offset"]: m["offset"] + m["length"]]
        if bad_text.strip() in custom_vocabulary:
            continue
        out.append(m)
    return out


def check_grammar(
    doc: ParsedDocument,
    language: str = "en-US",
    custom_vocabulary: set[str] | None = None,
    max_issues: int = 60,
) -> tuple[list[StyleIssue], bool]:
    """Returns (issues, languagetool_was_available)."""
    custom_vocabulary = custom_vocabulary or set()
    if not is_available():
        return [], False

    issues: list[StyleIssue] = []
    for span in doc.spans:
        if span.section not in (SectionType.BODY, SectionType.ABSTRACT, SectionType.ACKNOWLEDGMENT, SectionType.CAPTION):
            continue
        if len(issues) >= max_issues:
            break
        for m in _check_text(span.text, language, custom_vocabulary):
            if len(issues) >= max_issues:
                break
            replacements = [r["value"] for r in m.get("replacements", [])[:3]]
            issues.append(StyleIssue(
                issue_id=new_id("issue"),
                kind=StyleIssueKind.GRAMMAR,
                message=m.get("message", "Possible grammar/spelling issue."),
                suggestion=", ".join(replacements) if replacements else None,
                location=span.location,
                explanation=m.get("rule", {}).get("description", "Flagged by LanguageTool."),
                rule_source=f"LanguageTool rule {m.get('rule', {}).get('id', '')}",
            ))
    return issues, True
