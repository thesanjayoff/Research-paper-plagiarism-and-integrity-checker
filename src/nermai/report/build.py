from __future__ import annotations

import datetime

from nermai.aggregate import (
    aggregate_by_section,
    aggregate_by_source,
    aggregate_by_type,
    max_single_source_overlap,
    overall_similarity,
)
from nermai.config import APP_NAME
from nermai.models import (
    HiddenContentFinding,
    MatchSpan,
    ParsedDocument,
    ReferenceRecord,
    Report,
    ReportOverview,
    StyleIssue,
    new_id,
)

STANDARD_CANNOT_SEE = [
    "Content behind a paywall that is not in the local index or your My References folder.",
    "Books, theses, and reports not published in an open-access repository.",
    "The visual content of figures, images, and charts (only captions are checked).",
    "Equations (excluded from text matching by design).",
    "Anything outside the index's field/year coverage - see 'Index coverage' below.",
    "Any web page, unless you explicitly enabled web checking for this document.",
]


def build_report(
    doc: ParsedDocument,
    matches: list[MatchSpan],
    references: list[ReferenceRecord] | None = None,
    hidden_findings: list[HiddenContentFinding] | None = None,
    style_issues: list[StyleIssue] | None = None,
    index_stats: dict | None = None,
    privacy_note: str = "",
) -> Report:
    references = references or []
    hidden_findings = hidden_findings or []
    style_issues = style_issues or []

    by_section = aggregate_by_section(doc, matches)
    by_source = aggregate_by_source(matches)
    by_type = aggregate_by_type(matches)
    max_source_id, max_ratio = max_single_source_overlap(doc, matches)
    overall = overall_similarity(doc, matches)

    overview = ReportOverview(
        total_tokens=overall["total_tokens"],
        overall_ratio=overall["overall_ratio"],
        overall_ratio_excluding_common_phrase=overall["overall_ratio_excluding_common_phrase"],
        match_count=overall["match_count"],
        max_single_source_id=max_source_id,
        max_single_source_ratio=max_ratio,
        by_section={k: {"total_tokens": v.total_tokens, "matched_tokens": v.matched_tokens, "ratio": v.ratio,
                         "match_counts": dict(v.match_counts)} for k, v in by_section.items()},
        by_source=sorted(
            [
                {
                    "source_id": v.source_id, "title": v.title, "collection": v.collection,
                    "url": v.url, "doi": v.doi, "matched_tokens": v.matched_tokens,
                    "match_count": v.match_count, "match_types": dict(v.match_types),
                }
                for v in by_source.values()
            ],
            key=lambda r: -r["matched_tokens"],
        ),
        by_match_type=dict(by_type),
    )

    cannot_see = list(STANDARD_CANNOT_SEE)
    if index_stats:
        cannot_see.append(
            f"The local index currently holds {index_stats.get('sources', 0)} source document(s) - "
            "treat any 'no match found' result as bounded by that coverage, not as proof of originality."
        )

    return Report(
        report_id=new_id("report"),
        generated_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        app_name=APP_NAME,
        doc_title=doc.title,
        source_path=doc.source_path,
        parser=doc.parser.value,
        page_count=doc.page_count,
        overview=overview,
        matches=matches,
        references=references,
        hidden_findings=hidden_findings,
        style_issues=style_issues,
        parser_warnings=doc.warnings,
        index_coverage=index_stats or {},
        cannot_see=cannot_see,
        privacy_note=privacy_note,
    )
