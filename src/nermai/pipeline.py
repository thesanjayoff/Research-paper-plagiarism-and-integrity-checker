"""The single orchestrator both the CLI and the web app call: parse a
manuscript, run lexical + semantic matching, verify references, scan for
hidden content, run the writing-assistant checks, and build the Report.
Kept in one place so "what does a full check actually do" has one answer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from nermai.boilerplate import BoilerplateFilter
from nermai.config import CACHE_DIR, DEFAULT_MATCHING_CONFIG, DEFAULT_PRIVACY_POLICY, MatchingConfig, PrivacyPolicy
from nermai.fingerprint.index import InvertedIndex
from nermai.hidden.docx_scan import scan_docx_hidden_content
from nermai.hidden.pdf_scan import scan_pdf_hidden_content
from nermai.match import MatchOptions, match_document
from nermai.models import HiddenContentFinding, MatchSpan, ParsedDocument, StyleIssue, new_id
from nermai.overleaf import extract_overleaf_project
from nermai.parsing.base import ParseError
from nermai.parsing.sandbox import parse_file_sandboxed
from nermai.references.intext import check_citation_consistency
from nermai.references.parse import parse_reference_list
from nermai.references.style_ieee import annotate_ieee_style
from nermai.references.verify import verify_all
from nermai.report.build import build_report
from nermai.semantic.embed import Embedder
from nermai.semantic.match import semantic_match_document
from nermai.writing.grammar import check_grammar
from nermai.writing.ieee_structure import check_ieee_structure
from nermai.writing.readability import check_readability
from nermai.writing.style_checks import check_style


@dataclass
class CheckOptions:
    password: Optional[str] = None
    ocr: bool = False
    enable_semantic: bool = True
    enable_grammar: bool = True
    enable_hidden_content: bool = True
    enable_ieee_structure: bool = True
    enable_style: bool = True
    enable_reference_check: bool = True
    custom_vocabulary: set[str] = field(default_factory=set)
    ieee_rules_path: Optional[str] = None
    privacy_policy: PrivacyPolicy = field(default_factory=lambda: DEFAULT_PRIVACY_POLICY)
    matching_config: MatchingConfig = field(default_factory=lambda: DEFAULT_MATCHING_CONFIG)
    exclude_source_ids: set[str] = field(default_factory=set)


@dataclass
class CheckResult:
    doc: ParsedDocument
    matches: list[MatchSpan]
    hidden_findings: list[HiddenContentFinding]
    style_issues: list[StyleIssue]
    report: object


def run_check(file_path: str, index: InvertedIndex, options: CheckOptions | None = None):
    options = options or CheckOptions()
    path = Path(file_path)

    if path.suffix.lower() == ".zip":
        # An Overleaf "Download as zip" project export: extract it and run the
        # usual LaTeX parser (which already resolves \input/\include across
        # multiple files) on its detected main .tex file.
        project_dir = CACHE_DIR / "overleaf_projects" / new_id("proj")
        path = extract_overleaf_project(path, project_dir)

    doc = parse_file_sandboxed(str(path), password=options.password, ocr=options.ocr)

    boilerplate = BoilerplateFilter(index, total_indexed_docs=max(index.stats()["sources"], 1))
    matches = match_document(
        doc, index, boilerplate_filter=boilerplate, cfg=options.matching_config,
        options=MatchOptions(), exclude_source_ids=options.exclude_source_ids,
    )

    if options.enable_semantic:
        matched_span_ids = {sid for m in matches for sid in m.draft_span_ids}
        try:
            embedder = Embedder()
            semantic_matches = semantic_match_document(
                doc, index, embedder, matched_span_ids, cfg=options.matching_config,
            )
            matches.extend(semantic_matches)
        except Exception as exc:
            doc.warnings.append(f"Semantic matching skipped due to an internal error: {exc}")

    references = []
    if doc.reference_entries_raw:
        references = parse_reference_list(doc.reference_entries_raw)
        annotate_ieee_style(references)
        if options.enable_reference_check:
            references = verify_all(references, options.privacy_policy)

    style_issues: list[StyleIssue] = []
    if options.enable_ieee_structure:
        rules = None
        if options.ieee_rules_path:
            from nermai.writing.ieee_structure import load_rules

            rules = load_rules(options.ieee_rules_path)
        style_issues.extend(check_ieee_structure(doc, rules))
    if options.enable_style:
        style_issues.extend(check_style(doc, custom_vocabulary=options.custom_vocabulary))
        style_issues.extend(check_readability(doc))
    if references:
        style_issues.extend(check_citation_consistency(doc, references))
    if options.enable_grammar:
        grammar_issues, lt_available = check_grammar(doc, custom_vocabulary=options.custom_vocabulary)
        style_issues.extend(grammar_issues)
        if not lt_available:
            doc.warnings.append(
                "Grammar checking was skipped: no local LanguageTool server was found at the configured URL."
            )

    hidden_findings: list[HiddenContentFinding] = []
    if options.enable_hidden_content:
        try:
            if path.suffix.lower() == ".pdf":
                hidden_findings = scan_pdf_hidden_content(str(path))
            elif path.suffix.lower() == ".docx":
                hidden_findings = scan_docx_hidden_content(str(path))
        except ParseError:
            pass
        except Exception as exc:
            doc.warnings.append(f"Hidden-content scan skipped due to an internal error: {exc}")

    privacy_note = (
        "Reference verification: " + ("enabled" if options.privacy_policy.allow_reference_verification else "disabled (default)")
        + ". Web similarity checking: " + ("enabled" if options.privacy_policy.allow_web_similarity_check else "disabled (default)")
        + ". AI assist: " + ("enabled" if options.privacy_policy.allow_ai_assist else "disabled (default)")
        + ". The manuscript body text itself is never sent anywhere by this check."
    )

    report = build_report(
        doc, matches, references=references, hidden_findings=hidden_findings,
        style_issues=style_issues, index_stats=index.stats(), privacy_note=privacy_note,
    )

    return CheckResult(doc=doc, matches=matches, hidden_findings=hidden_findings, style_issues=style_issues, report=report)
