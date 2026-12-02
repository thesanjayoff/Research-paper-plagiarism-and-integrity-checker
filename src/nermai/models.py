"""Core data model shared by parsing, matching, classification, and reporting.

Keeping these as plain dataclasses (not an ORM) because everything here is
just local, transient analysis state - there is no shared database.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class SectionType(str, Enum):
    TITLE = "title"
    ABSTRACT = "abstract"
    INDEX_TERMS = "index_terms"
    HEADING = "heading"
    BODY = "body"
    QUOTE = "quote"
    CAPTION = "caption"
    EQUATION = "equation"
    FOOTNOTE = "footnote"
    ACKNOWLEDGMENT = "acknowledgment"
    REFERENCE_LIST = "reference_list"
    UNKNOWN = "unknown"


class ParserKind(str, Enum):
    LATEX = "latex"
    PDF_GROBID = "pdf_grobid"
    PDF_FALLBACK = "pdf_fallback"
    DOCX = "docx"
    PLAINTEXT = "plaintext"


@dataclass
class SourceLocation:
    """Maps a span of extracted text back to its position in the original file."""

    file_path: str
    page: Optional[int] = None          # 1-indexed page number (PDF/DOCX)
    line: Optional[int] = None          # 1-indexed line number (LaTeX/plaintext)
    char_start: Optional[int] = None    # offset into the original source file
    char_end: Optional[int] = None
    bbox: Optional[tuple[float, float, float, float]] = None  # x0, y0, x1, y1 (PDF)


@dataclass
class Span:
    """A tagged, located piece of extracted text."""

    span_id: str
    text: str
    section: SectionType
    location: SourceLocation
    citation_markers: list[str] = field(default_factory=list)  # e.g. ["[3]", "[7]-[9]"]
    is_quoted: bool = False
    heading_path: tuple[str, ...] = field(default_factory=tuple)  # e.g. ("III", "Methodology")
    order_index: int = 0  # position of this span within the document, for section mapping


@dataclass
class ParsedDocument:
    doc_id: str
    source_path: str
    parser: ParserKind
    title: Optional[str] = None
    spans: list[Span] = field(default_factory=list)
    reference_entries_raw: list[str] = field(default_factory=list)  # raw reference-list lines/entries
    warnings: list[str] = field(default_factory=list)
    page_count: Optional[int] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def body_spans(self) -> list[Span]:
        excluded = {SectionType.EQUATION, SectionType.REFERENCE_LIST}
        return [s for s in self.spans if s.section not in excluded]


class MatchType(str, Enum):
    QUOTED_CITED = "quoted_cited"
    CITED_PARAPHRASE = "cited_paraphrase"
    UNCITED_VERBATIM = "uncited_verbatim"
    UNCITED_PARAPHRASE = "uncited_paraphrase"
    COMMON_PHRASE = "common_phrase"
    SELF_OVERLAP = "self_overlap"
    OWN_REFERENCE_OVERLAP = "own_reference_overlap"
    UNCLEAR = "unclear"


class MatchMethod(str, Enum):
    LEXICAL_ALIGNMENT = "lexical_alignment"
    SEMANTIC = "semantic"
    CROSS_LANGUAGE = "cross_language"


@dataclass
class SourceRef:
    """Identifies a candidate source document the draft was matched against."""

    source_id: str
    title: str
    collection: str  # e.g. "demo_corpus", "my_references", "my_earlier_papers", "arxiv"
    url: Optional[str] = None
    doi: Optional[str] = None
    licence: Optional[str] = None
    snippet_only: bool = True  # we store/display only short snippets, never full text


@dataclass
class MatchSpan:
    match_id: str
    draft_span_ids: list[str]
    draft_text: str
    draft_location: SourceLocation
    source: SourceRef
    source_text: str
    method: MatchMethod
    similarity: float  # 0..1, ratio over the matched region, NOT a document-level verdict
    match_type: MatchType
    token_count: int
    confidence: float  # 0..1
    rationale: str  # short human-readable "why classified this way"
    user_override: Optional[MatchType] = None
    user_note: str = ""


class RefVerificationStatus(str, Enum):
    VERIFIED = "verified"
    PARTIAL = "partial"
    NOT_FOUND = "not_found"
    RETRACTED = "retracted"
    SKIPPED_OFFLINE = "skipped_offline"


@dataclass
class ReferenceRecord:
    ref_id: str
    raw_text: str
    order_in_list: int
    authors: list[str] = field(default_factory=list)
    title: Optional[str] = None
    venue: Optional[str] = None
    year: Optional[str] = None
    doi: Optional[str] = None
    url: Optional[str] = None
    pages: Optional[str] = None
    volume: Optional[str] = None
    verification: RefVerificationStatus = RefVerificationStatus.SKIPPED_OFFLINE
    verification_evidence: dict[str, Any] = field(default_factory=dict)
    cited_in_text: list[str] = field(default_factory=list)  # marker strings found in body, e.g. "[3]"
    ieee_style_diffs: list[str] = field(default_factory=list)


class HiddenContentKind(str, Enum):
    WHITE_OR_NEAR_BACKGROUND_TEXT = "white_or_near_background_text"
    TINY_FONT = "tiny_font"
    OFF_PAGE_TEXT = "off_page_text"
    TEXT_BEHIND_IMAGE = "text_behind_image"
    ZERO_WIDTH_CHARACTERS = "zero_width_characters"
    HOMOGLYPH_SUBSTITUTION = "homoglyph_substitution"
    EMBEDDED_AI_INSTRUCTION = "embedded_ai_instruction"
    SUSPICIOUS_METADATA = "suspicious_metadata"
    TRACKED_CHANGE_OR_COMMENT = "tracked_change_or_comment"


@dataclass
class HiddenContentFinding:
    finding_id: str
    kind: HiddenContentKind
    description: str
    location: SourceLocation
    preview: str
    severity: str = "info"  # info | warning


class StyleIssueKind(str, Enum):
    GRAMMAR = "grammar"
    LONG_SENTENCE = "long_sentence"
    PASSIVE_VOICE = "passive_voice"
    VAGUE_WORD = "vague_word"
    HEDGING = "hedging"
    REPEATED_WORD = "repeated_word"
    INCONSISTENT_TERMINOLOGY = "inconsistent_terminology"
    UNDEFINED_ACRONYM = "undefined_acronym"
    UNDEFINED_SYMBOL = "undefined_symbol"
    INCONSISTENT_TENSE = "inconsistent_tense"
    VAGUE_REFERENCE = "vague_reference"
    STRUCTURE = "structure"
    READABILITY = "readability"


@dataclass
class StyleIssue:
    issue_id: str
    kind: StyleIssueKind
    message: str
    suggestion: Optional[str]
    location: SourceLocation
    explanation: str
    rule_source: str = ""  # where the rule/number came from (e.g. "IEEE template v1.9, section 2")


@dataclass
class ReportOverview:
    total_tokens: int
    overall_ratio: float
    overall_ratio_excluding_common_phrase: float
    match_count: int
    max_single_source_id: Optional[str]
    max_single_source_ratio: float
    by_section: dict[str, dict[str, Any]] = field(default_factory=dict)
    by_source: list[dict[str, Any]] = field(default_factory=list)
    by_match_type: dict[str, int] = field(default_factory=dict)


INTERPRETATION_NOTE = (
    "A similarity match is not a plagiarism verdict. It means this passage's wording or meaning "
    "closely matches something already indexed - the same idea, a quotation, a citation style, "
    "a common phrase, or your own earlier writing can all produce a match. Read the per-match "
    "evidence and classification before concluding anything about originality."
)


@dataclass
class Report:
    report_id: str
    generated_at: str
    app_name: str
    doc_title: Optional[str]
    source_path: str
    parser: str
    page_count: Optional[int]
    overview: ReportOverview
    matches: list[MatchSpan] = field(default_factory=list)
    references: list[ReferenceRecord] = field(default_factory=list)
    hidden_findings: list[HiddenContentFinding] = field(default_factory=list)
    style_issues: list[StyleIssue] = field(default_factory=list)
    parser_warnings: list[str] = field(default_factory=list)
    index_coverage: dict[str, Any] = field(default_factory=dict)
    cannot_see: list[str] = field(default_factory=list)
    interpretation_note: str = INTERPRETATION_NOTE
    privacy_note: str = ""


class JSONEncoder(json.JSONEncoder):
    def default(self, o: Any) -> Any:
        if isinstance(o, Enum):
            return o.value
        if isinstance(o, Path):
            return str(o)
        if hasattr(o, "__dataclass_fields__"):
            return asdict(o)
        return super().default(o)


def to_json(obj: Any, **kwargs: Any) -> str:
    return json.dumps(obj, cls=JSONEncoder, ensure_ascii=False, **kwargs)
