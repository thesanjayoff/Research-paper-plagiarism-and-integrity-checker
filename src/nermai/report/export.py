"""Exporters: JSON (full data), an action checklist, static HTML, and PDF.

The interactive side-by-side viewer lives in the web app (nermai.web.app);
these are the "take it with you" artifacts.
"""
from __future__ import annotations

import html
from pathlib import Path

from nermai.models import MatchType, Report, to_json
from nermai.config import APP_NAME

NEEDS_ATTENTION_TYPES = {
    MatchType.UNCITED_VERBATIM,
    MatchType.UNCITED_PARAPHRASE,
    MatchType.CITED_PARAPHRASE,
    MatchType.UNCLEAR,
}


def to_json_str(report: Report) -> str:
    return to_json(report, indent=2)


def build_checklist(report: Report) -> list[str]:
    items: list[str] = []
    for m in report.matches:
        eff = m.user_override or m.match_type
        if eff in NEEDS_ATTENTION_TYPES:
            items.append(
                f"[{eff.value}] \"{m.draft_text[:70].strip()}...\" closely matches "
                f"{m.source.title} - {m.rationale}"
            )
    for ref in report.references:
        if ref.verification.value in ("not_found", "retracted", "partial"):
            items.append(
                f"[reference] \"{(ref.title or ref.raw_text)[:70]}\" is {ref.verification.value.replace('_', ' ')} "
                "- verify manually before submission."
            )
        if ref.ieee_style_diffs:
            items.append(f"[reference style] Entry {ref.order_in_list}: " + "; ".join(ref.ieee_style_diffs))
    for f in report.hidden_findings:
        items.append(f"[hidden content] {f.kind.value.replace('_', ' ')}: {f.description}")
    for issue in report.style_issues:
        items.append(f"[style] {issue.message}" + (f" Suggestion: {issue.suggestion}" if issue.suggestion else ""))
    if not items:
        items.append("No outstanding issues were found by this check. Review the full report anyway.")
    return items


def render_html(report: Report) -> str:
    e = html.escape
    rows = []
    for m in report.matches:
        eff = (m.user_override or m.match_type).value
        rows.append(
            f"<tr><td>{e(eff)}</td><td>{m.similarity:.0%}</td><td>{e(m.source.title)}"
            f"<br><small>{e(m.source.collection)}</small></td>"
            f"<td>{e(m.draft_text[:140])}</td><td>{e(m.rationale)}</td></tr>"
        )

    ref_rows = []
    for r in report.references:
        ref_rows.append(
            f"<tr><td>{r.order_in_list}</td><td>{e(r.title or r.raw_text[:80])}</td>"
            f"<td>{e(r.verification.value)}</td><td>{e('; '.join(r.ieee_style_diffs))}</td></tr>"
        )

    hidden_rows = [
        f"<li><b>{e(f.kind.value.replace('_',' '))}</b> - {e(f.description)} "
        f"({e(f.location.file_path)}{', page ' + str(f.location.page) if f.location.page else ''})</li>"
        for f in report.hidden_findings
    ]

    style_rows = [f"<li><b>{e(s.kind.value)}</b>: {e(s.message)}</li>" for s in report.style_issues]

    cannot_see = "".join(f"<li>{e(c)}</li>" for c in report.cannot_see)
    checklist = "".join(f"<li>{e(c)}</li>" for c in build_checklist(report))

    by_source_rows = "".join(
        f"<tr><td>{e(s['title'])}</td><td>{e(s['collection'])}</td><td>{s['matched_tokens']}</td>"
        f"<td>{s['match_count']}</td></tr>"
        for s in report.overview.by_source
    )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{e(APP_NAME)} report - {e(report.doc_title or '')}</title>
<style>
body {{ font-family: 'Segoe UI', Arial, sans-serif; margin: 2rem; color: #1a1a1a; max-width: 1100px; }}
h1, h2 {{ color: #1f3a5f; }}
table {{ border-collapse: collapse; width: 100%; margin-bottom: 1.5rem; }}
th, td {{ border: 1px solid #ddd; padding: 6px 8px; text-align: left; vertical-align: top; font-size: 0.92rem; }}
th {{ background: #f0f3f7; }}
.note {{ background: #fff8e1; border-left: 4px solid #e8b400; padding: 10px 14px; margin-bottom: 1.5rem; }}
.badge {{ display: inline-block; padding: 2px 8px; border-radius: 10px; background: #e0e7ff; font-size: 0.85rem; }}
</style></head>
<body>
<h1>{e(APP_NAME)} report</h1>
<p><b>{e(report.doc_title or report.source_path)}</b> &middot; parsed with {e(report.parser)} &middot; generated {e(report.generated_at)}</p>
<div class="note"><b>How to read this report:</b> {e(report.interpretation_note)}</div>

<h2>Overview</h2>
<ul>
<li>Overall matched ratio (union of flagged spans): <b>{report.overview.overall_ratio:.1%}</b>
  of {report.overview.total_tokens} words, across {report.overview.match_count} matches.</li>
<li>Excluding common-phrase matches: <b>{report.overview.overall_ratio_excluding_common_phrase:.1%}</b></li>
<li>Largest single-source overlap: <b>{e(report.overview.max_single_source_id or 'none')}</b>
  ({report.overview.max_single_source_ratio:.1%} of the document)</li>
</ul>

<h3>By source</h3>
<table><tr><th>Source</th><th>Collection</th><th>Matched words</th><th>Match count</th></tr>
{by_source_rows}</table>

<h3>Matches</h3>
<table><tr><th>Type</th><th>Similarity</th><th>Source</th><th>Draft text</th><th>Why classified this way</th></tr>
{''.join(rows) or '<tr><td colspan=5>No matches found against the current index.</td></tr>'}</table>

<h2>Reference verification</h2>
<table><tr><th>#</th><th>Title</th><th>Status</th><th>IEEE style differences</th></tr>
{''.join(ref_rows) or '<tr><td colspan=4>No references were checked (verification likely disabled or offline).</td></tr>'}</table>

<h2>Hidden content findings</h2>
<ul>{''.join(hidden_rows) or '<li>None found.</li>'}</ul>

<h2>Writing and structure issues</h2>
<ul>{''.join(style_rows) or '<li>None found.</li>'}</ul>

<h2>Action checklist</h2>
<ul>{checklist}</ul>

<h2>What this report cannot see</h2>
<ul>{cannot_see}</ul>

<p><small>{e(report.privacy_note)}</small></p>
</body></html>"""


def write_html(report: Report, path: str | Path) -> Path:
    path = Path(path)
    path.write_text(render_html(report), encoding="utf-8")
    return path


def write_json(report: Report, path: str | Path) -> Path:
    path = Path(path)
    path.write_text(to_json_str(report), encoding="utf-8")
    return path


def write_pdf(report: Report, path: str | Path) -> Path:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    def mc(text: str, size: int = 10, style: str = "", line_h: int = 6) -> None:
        pdf.set_font("Helvetica", style, size)
        pdf.set_x(pdf.l_margin)
        safe = text.encode("latin-1", "replace").decode("latin-1")
        pdf.multi_cell(pdf.epw, line_h, safe)

    mc(f"{APP_NAME} report", size=16, style="B", line_h=10)
    mc(f"{report.doc_title or report.source_path}\nGenerated {report.generated_at}", size=11, line_h=7)
    pdf.ln(2)
    mc(report.interpretation_note, size=10, style="I")
    pdf.ln(3)

    mc("Overview", size=13, style="B", line_h=8)
    mc(
        f"Overall matched ratio: {report.overview.overall_ratio:.1%} of "
        f"{report.overview.total_tokens} words across {report.overview.match_count} matches.\n"
        f"Excluding common phrases: {report.overview.overall_ratio_excluding_common_phrase:.1%}\n"
        f"Largest single-source overlap: {report.overview.max_single_source_id or 'none'} "
        f"({report.overview.max_single_source_ratio:.1%})"
    )
    pdf.ln(2)

    mc("Action checklist", size=13, style="B", line_h=8)
    for item in build_checklist(report):
        mc(f"- {item}")

    pdf.ln(2)
    mc("What this report cannot see", size=13, style="B", line_h=8)
    for c in report.cannot_see:
        mc(f"- {c}")

    path = Path(path)
    pdf.output(str(path))
    return path
