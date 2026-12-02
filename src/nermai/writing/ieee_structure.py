"""IEEE structure/format checks, driven by a YAML rules file (default:
data/rules/ieee_template_rules.yaml, transcribed from the public IEEE
conference template) rather than hardcoded numbers, so the report can cite
exactly where each rule comes from and a different venue's CFP can be
substituted by pointing at a different rules file.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from nermai.config import RULES_DIR
from nermai.models import ParsedDocument, SectionType, StyleIssue, StyleIssueKind, new_id

DEFAULT_RULES_PATH = RULES_DIR / "ieee_template_rules.yaml"

FIG_CAPTION_RE = re.compile(r"^Fig\.?\s*(\d+)", re.IGNORECASE)
TABLE_CAPTION_RE = re.compile(r"^TABLE\s*(\d+|[IVXLC]+)", re.IGNORECASE)


def load_rules(path: Path | str | None = None) -> dict:
    path = Path(path) if path else DEFAULT_RULES_PATH
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _issue(kind, message, suggestion, location, explanation, rule_source) -> StyleIssue:
    return StyleIssue(new_id("issue"), kind, message, suggestion, location, explanation, rule_source)


def check_ieee_structure(doc: ParsedDocument, rules: dict | None = None) -> list[StyleIssue]:
    rules = rules or load_rules()
    issues: list[StyleIssue] = []
    headings = [s.text.strip().lower().rstrip(".:") for s in doc.spans if s.section == SectionType.HEADING]
    first_location = doc.spans[0].location if doc.spans else None

    section_type_aliases = {"references": SectionType.REFERENCE_LIST, "abstract": SectionType.ABSTRACT}
    for req in rules.get("required_sections", []):
        name = req["name"]
        present = any(
            name in h or (name == "conclusion" and "conclusions" in h) for h in headings
        )
        if not present and name in section_type_aliases:
            present = any(s.section == section_type_aliases[name] for s in doc.spans)
        if not present:
            issues.append(_issue(
                StyleIssueKind.STRUCTURE,
                f"No '{name.title()}' section was found.",
                f"Add a '{name.title()}' section.",
                first_location,
                "Required by the structure rules this check is using.",
                req.get("source", ""),
            ))

    abstract_spans = [s for s in doc.spans if s.section == SectionType.ABSTRACT]
    if abstract_spans:
        wc_rule = rules.get("abstract_word_count", {})
        word_count = sum(len(s.text.split()) for s in abstract_spans)
        if wc_rule and not (wc_rule.get("min", 0) <= word_count <= wc_rule.get("max", 10_000)):
            issues.append(_issue(
                StyleIssueKind.STRUCTURE,
                f"Abstract is {word_count} words (expected {wc_rule.get('min')}-{wc_rule.get('max')}).",
                "Trim or expand the abstract to fit the expected range.",
                abstract_spans[0].location,
                "Abstract length guidance.",
                wc_rule.get("source", ""),
            ))

    index_rule = rules.get("index_terms_required", {})
    index_spans = [s for s in doc.spans if s.section == SectionType.INDEX_TERMS]
    if index_rule.get("value") and not index_spans:
        issues.append(_issue(
            StyleIssueKind.STRUCTURE,
            "No 'Index Terms' / keywords section was found.",
            "Add an Index Terms section listing 3-8 keywords.",
            first_location,
            "IEEE papers are expected to list index terms/keywords.",
            index_rule.get("source", ""),
        ))
    elif index_spans:
        count_rule = rules.get("index_terms_count", {})
        n_terms = len(re.split(r"[,;]", index_spans[0].text.strip())) if index_spans[0].text.strip() else 0
        if count_rule and not (count_rule.get("min", 0) <= n_terms <= count_rule.get("max", 100)):
            issues.append(_issue(
                StyleIssueKind.STRUCTURE,
                f"Found {n_terms} index terms (expected {count_rule.get('min')}-{count_rule.get('max')}).",
                "Adjust the number of index terms.",
                index_spans[0].location,
                "Index-term count guidance.",
                count_rule.get("source", ""),
            ))

    page_rule = rules.get("page_limit", {})
    if page_rule.get("value") and doc.page_count and doc.page_count > page_rule["value"]:
        issues.append(_issue(
            StyleIssueKind.STRUCTURE,
            f"Document is {doc.page_count} pages (limit is {page_rule['value']}).",
            "Shorten the paper, or confirm the venue's actual page limit if different.",
            first_location,
            "Page-limit guidance - override with the actual venue CFP if this default does not apply.",
            page_rule.get("source", ""),
        ))

    captions = [s for s in doc.spans if s.section == SectionType.CAPTION]
    fig_numbers, table_numbers = [], []
    for c in captions:
        fm = FIG_CAPTION_RE.match(c.text.strip())
        tm = TABLE_CAPTION_RE.match(c.text.strip())
        if fm:
            fig_numbers.append((fm.group(1), c))
        elif tm:
            table_numbers.append((tm.group(1), c))
        else:
            fig_rule = rules.get("figure_caption_style", {})
            issues.append(_issue(
                StyleIssueKind.STRUCTURE,
                f"Caption does not match the expected 'Fig. N.' / 'TABLE N' pattern: \"{c.text[:60]}\"",
                "Use 'Fig. N. Caption text.' for figures or 'TABLE N' for tables.",
                c.location,
                "IEEE caption numbering/style convention.",
                fig_rule.get("source", ""),
            ))

    seen_fig_nums = [n for n, _ in fig_numbers if n.isdigit()]
    if seen_fig_nums:
        expected = [str(i) for i in range(1, len(seen_fig_nums) + 1)]
        if seen_fig_nums != expected:
            issues.append(_issue(
                StyleIssueKind.STRUCTURE,
                f"Figure numbering is {seen_fig_nums}, not sequential from 1.",
                "Renumber figures sequentially in order of first reference.",
                fig_numbers[0][1].location,
                "IEEE figures are numbered sequentially.",
                rules.get("figure_caption_style", {}).get("source", ""),
            ))

    return issues
