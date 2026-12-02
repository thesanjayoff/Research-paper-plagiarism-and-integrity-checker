"""LaTeX parser: resolves \\input/\\include across a multi-file project, then
extracts tagged spans (title, abstract, index terms, headings, body, quotes,
captions, equations, footnotes, acknowledgments, references) while keeping a
precise map from every span back to its source file and line.

This is a heuristic, regex-based parser (not a full TeX engine). It is built
to handle typical IEEE-style CS/EE papers well, not arbitrary TeX.
"""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from pathlib import Path

from nermai.models import ParsedDocument, ParserKind, SectionType, SourceLocation, Span, new_id
from nermai.parsing.base import Parser, ParseError, extract_citation_markers

MAX_FILES = 200
MAX_TOTAL_CHARS = 20_000_000  # sandbox guard against maliciously huge \input chains
MAX_DEPTH = 25

INPUT_RE = re.compile(r"(?<!\\)\\(input|include)\{([^}]+)\}")
COMMENT_RE = re.compile(r"(?<!\\)%.*")

CITE_RE = re.compile(r"\\(?:cite|citep|citet|citeauthor|citeyear)\*?(?:\[[^\]]*\])?\{([^}]*)\}")
FOOTNOTE_CMD_RE = re.compile(r"\\footnote\{")
TITLE_CMD_RE = re.compile(r"\\title\{")
SECTION_CMD_RE = re.compile(r"\\(section|subsection|subsubsection|paragraph)\*?\{")
BEGIN_ENV_RE = re.compile(r"\\begin\{([A-Za-z*]+)\}")
END_ENV_RE = re.compile(r"\\end\{([A-Za-z*]+)\}")
CAPTION_CMD_RE = re.compile(r"\\caption\{")
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}")
BIBLIOGRAPHY_FILE_RE = re.compile(r"\\bibliography\{([^}]+)\}")
KEYWORDS_ENVS = {"ieeekeywords", "keywords", "IEEEkeywords"}
QUOTE_ENVS = {"quote", "quotation", "displayquote"}
MATH_ENVS = {
    "equation", "equation*", "align", "align*", "gather", "gather*",
    "multline", "multline*", "eqnarray", "eqnarray*", "math", "displaymath",
}
BIBLIOGRAPHY_ENVS = {"thebibliography"}
ACK_HEADING_RE = re.compile(r"acknowledg(e)?ments?", re.IGNORECASE)
REFERENCES_HEADING_RE = re.compile(r"^references?$", re.IGNORECASE)


@dataclass
class _LineInfo:
    file: str
    line_no: int
    char_start: int  # offset into merged text where this line begins


def _strip_comment(line: str) -> str:
    # Replace comment content with spaces (not removal) so offsets stay aligned.
    m = COMMENT_RE.search(line)
    if not m:
        return line
    return line[: m.start()] + " " * (len(line) - m.start())


def _resolve_inputs(main_path: Path, _seen: set[Path] | None = None, _depth: int = 0) -> tuple[str, list[_LineInfo]]:
    if _seen is None:
        _seen = set()
    if _depth > MAX_DEPTH:
        raise ParseError("LaTeX \\input nesting too deep (possible cycle); aborting for safety.")
    resolved_path = main_path.resolve()
    if resolved_path in _seen:
        return "", []
    if len(_seen) >= MAX_FILES:
        raise ParseError("Too many LaTeX source files referenced; aborting for safety.")
    _seen.add(resolved_path)

    if not resolved_path.exists():
        return "", []

    text = resolved_path.read_text(encoding="utf-8", errors="replace")
    merged_parts: list[str] = []
    infos: list[_LineInfo] = []
    offset = 0

    for i, raw_line in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw_line)
        m = INPUT_RE.search(line)
        if m:
            target = m.group(2)
            if not target.endswith(".tex") and "." not in Path(target).name:
                target = target + ".tex"
            target_path = (resolved_path.parent / target)
            try:
                sub_text, sub_infos = _resolve_inputs(target_path, _seen, _depth + 1)
            except ParseError:
                sub_text, sub_infos = "", []
            before = line[: m.start()]
            after = line[m.end():]
            combined_line = before  # keep "before" on this file's line
            merged_parts.append(combined_line + "\n")
            infos.append(_LineInfo(str(resolved_path), i, offset))
            offset += len(combined_line) + 1
            if sub_text:
                merged_parts.append(sub_text)
                for info in sub_infos:
                    infos.append(_LineInfo(info.file, info.line_no, offset + info.char_start))
                offset += len(sub_text)
            if after.strip():
                merged_parts.append(after + "\n")
                infos.append(_LineInfo(str(resolved_path), i, offset))
                offset += len(after) + 1
        else:
            merged_parts.append(line + "\n")
            infos.append(_LineInfo(str(resolved_path), i, offset))
            offset += len(line) + 1

        if offset > MAX_TOTAL_CHARS:
            raise ParseError("LaTeX project exceeds safety size limit; aborting.")

    return "".join(merged_parts), infos


def _find_balanced(text: str, open_brace_idx: int) -> int:
    """Given the index of a '{', return the index of its matching '}'."""
    depth = 0
    i = open_brace_idx
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


def _extract_cmd_arg(text: str, cmd_re: re.Pattern) -> list[tuple[int, int, str]]:
    """Returns (full_start, full_end, inner_text) for each command match."""
    out = []
    for m in cmd_re.finditer(text):
        brace_idx = m.end() - 1
        if brace_idx >= len(text) or text[brace_idx] != "{":
            continue
        close_idx = _find_balanced(text, brace_idx)
        inner = text[brace_idx + 1 : close_idx]
        out.append((m.start(), close_idx + 1, inner))
    return out


def _clean_inline(text: str) -> str:
    """Light cleanup of remaining inline LaTeX markup for display/matching."""
    text = CITE_RE.sub(lambda m: "[" + m.group(1).replace(",", ",") + "]", text)
    text = re.sub(r"\\(textbf|textit|emph|underline|texttt|textsc)\{([^{}]*)\}", r"\2", text)
    text = re.sub(r"\\ref\{[^}]*\}", "[ref]", text)
    text = re.sub(r"\$[^$]*\$", " [eq] ", text)
    text = re.sub(r"\\[A-Za-z]+\*?(\[[^\]]*\])?(\{[^{}]*\})?", " ", text)
    text = re.sub(r"[{}]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


class LaTeXParser(Parser):
    def parse(self, path: str) -> ParsedDocument:
        main_path = Path(path)
        merged, infos = _resolve_inputs(main_path)
        if not merged.strip():
            raise ParseError(f"Could not read any content from {path}")

        line_starts = [info.char_start for info in infos]

        def locate(char_offset: int) -> SourceLocation:
            idx = bisect.bisect_right(line_starts, char_offset) - 1
            idx = max(0, min(idx, len(infos) - 1))
            info = infos[idx]
            return SourceLocation(
                file_path=info.file,
                line=info.line_no,
                char_start=char_offset,
                char_end=char_offset,
            )

        doc = ParsedDocument(doc_id=new_id("doc"), source_path=str(main_path), parser=ParserKind.LATEX)

        claimed: list[tuple[int, int]] = []  # regions already turned into spans

        def claim(start: int, end: int) -> None:
            claimed.append((start, end))

        order = 0

        # ---- title ----
        titles = _extract_cmd_arg(merged, TITLE_CMD_RE)
        if titles:
            start, end, inner = titles[0]
            clean = _clean_inline(inner)
            doc.title = clean[:300]
            doc.spans.append(
                Span(new_id("span"), clean, SectionType.TITLE, locate(start), order_index=order)
            )
            order += 1
            claim(start, end)

        # ---- bibliography file references (.bib) ----
        for m in BIBLIOGRAPHY_FILE_RE.finditer(merged):
            names = [n.strip() for n in m.group(1).split(",")]
            doc.metadata.setdefault("bib_files", [])
            for n in names:
                fname = n if n.endswith(".bib") else n + ".bib"
                doc.metadata["bib_files"].append(str((main_path.parent / fname)))

        # ---- environments: abstract, keywords, quotes, math, bibliography, figure/table captions ----
        env_stack: list[tuple[str, int]] = []
        begins = [(m.start(), m.end(), m.group(1)) for m in BEGIN_ENV_RE.finditer(merged)]
        ends = [(m.start(), m.end(), m.group(1)) for m in END_ENV_RE.finditer(merged)]
        events = sorted(
            [(s, e, name, "begin") for s, e, name in begins] + [(s, e, name, "end") for s, e, name in ends]
        )
        env_ranges: list[tuple[str, int, int]] = []  # (name, content_start, content_end)
        open_stack: list[tuple[str, int]] = []
        for s, e, name, kind in events:
            if kind == "begin":
                open_stack.append((name, e))
            else:
                for i in range(len(open_stack) - 1, -1, -1):
                    if open_stack[i][0] == name:
                        _, content_start = open_stack.pop(i)
                        env_ranges.append((name, content_start, s))
                        break

        for name, c_start, c_end in env_ranges:
            content = merged[c_start:c_end]
            lname = name.lower()
            if lname == "abstract":
                clean = _clean_inline(content)
                if clean:
                    doc.spans.append(
                        Span(new_id("span"), clean, SectionType.ABSTRACT, locate(c_start), order_index=order)
                    )
                    order += 1
                claim(c_start, c_end)
            elif lname in {k.lower() for k in KEYWORDS_ENVS}:
                clean = _clean_inline(content)
                if clean:
                    doc.spans.append(
                        Span(new_id("span"), clean, SectionType.INDEX_TERMS, locate(c_start), order_index=order)
                    )
                    order += 1
                claim(c_start, c_end)
            elif lname in BIBLIOGRAPHY_ENVS:
                for bm in BIBITEM_RE.finditer(content):
                    item_start = bm.end()
                    next_bm = BIBITEM_RE.search(content, item_start)
                    item_end = next_bm.start() if next_bm else len(content)
                    raw = _clean_inline(content[item_start:item_end])
                    if raw:
                        abs_start = c_start + item_start
                        doc.spans.append(
                            Span(new_id("span"), raw, SectionType.REFERENCE_LIST, locate(abs_start), order_index=order)
                        )
                        doc.reference_entries_raw.append(raw)
                        order += 1
                claim(c_start, c_end)
            elif lname in {m.lower() for m in MATH_ENVS}:
                doc.spans.append(
                    Span(new_id("span"), content.strip()[:200], SectionType.EQUATION, locate(c_start), order_index=order)
                )
                order += 1
                claim(c_start, c_end)
            elif lname in {q.lower() for q in QUOTE_ENVS}:
                clean = _clean_inline(content)
                if clean:
                    doc.spans.append(
                        Span(
                            new_id("span"), clean, SectionType.QUOTE, locate(c_start),
                            citation_markers=extract_citation_markers(clean), is_quoted=True, order_index=order,
                        )
                    )
                    order += 1
                claim(c_start, c_end)
            elif lname in {"figure", "figure*", "table", "table*"}:
                for cm_start, cm_end, cap_inner in _extract_cmd_arg(merged[c_start:c_end], CAPTION_CMD_RE):
                    abs_start = c_start + cm_start
                    clean = _clean_inline(cap_inner)
                    if clean:
                        doc.spans.append(
                            Span(new_id("span"), clean, SectionType.CAPTION, locate(abs_start), order_index=order)
                        )
                        order += 1
                    claim(abs_start, c_start + cm_end)

        # ---- footnotes ----
        for start, end, inner in _extract_cmd_arg(merged, FOOTNOTE_CMD_RE):
            clean = _clean_inline(inner)
            if clean:
                doc.spans.append(
                    Span(new_id("span"), clean, SectionType.FOOTNOTE, locate(start), order_index=order)
                )
                order += 1
            claim(start, end)

        # ---- sections / headings (build heading timeline, don't claim text itself) ----
        heading_events: list[tuple[int, int, str]] = []  # (char_pos, level, title)
        level_map = {"section": 0, "subsection": 1, "subsubsection": 2, "paragraph": 3}
        for m in SECTION_CMD_RE.finditer(merged):
            brace_idx = m.end() - 1
            if brace_idx >= len(merged) or merged[brace_idx] != "{":
                continue
            close_idx = _find_balanced(merged, brace_idx)
            title = _clean_inline(merged[brace_idx + 1 : close_idx])
            level = level_map[m.group(1)]
            heading_events.append((m.start(), level, title))
            doc.spans.append(
                Span(new_id("span"), title, SectionType.HEADING, locate(m.start()), order_index=order)
            )
            order += 1
            claim(m.start(), close_idx + 1)
        heading_events.sort()

        def heading_path_at(pos: int) -> tuple[str, ...]:
            stack: list[str] = []
            for ev_pos, level, title in heading_events:
                if ev_pos > pos:
                    break
                stack = stack[:level] + [title]
            return tuple(stack)

        def is_acknowledgment_at(pos: int) -> bool:
            path = heading_path_at(pos)
            return bool(path) and bool(ACK_HEADING_RE.search(path[-1]))

        def is_references_heading_at(pos: int) -> bool:
            path = heading_path_at(pos)
            return bool(path) and bool(REFERENCES_HEADING_RE.match(path[-1].strip()))

        # ---- remove claimed regions, then split remaining text into paragraphs ----
        claimed.sort()
        remaining_parts: list[tuple[int, str]] = []  # (abs_start, text)
        cursor = 0
        for start, end in claimed:
            if start > cursor:
                remaining_parts.append((cursor, merged[cursor:start]))
            cursor = max(cursor, end)
        if cursor < len(merged):
            remaining_parts.append((cursor, merged[cursor:]))

        for abs_start, chunk in remaining_parts:
            for pm in re.finditer(r"[^\n]*(?:\n(?!\s*\n)[^\n]*)*", chunk):
                para_raw = pm.group(0)
                if not para_raw.strip():
                    continue
                if re.match(r"^\s*\\(begin|end|usepackage|documentclass|maketitle|label|newcommand)", para_raw):
                    continue
                clean = _clean_inline(para_raw)
                if len(clean) < 3:
                    continue
                pos = abs_start + pm.start()
                if is_references_heading_at(pos) and REFERENCES_HEADING_RE.match(heading_path_at(pos)[-1] if heading_path_at(pos) else ""):
                    # stray reference-list text outside \bibitem (rare, e.g. manually typed refs)
                    section = SectionType.REFERENCE_LIST
                    doc.reference_entries_raw.append(clean)
                elif is_acknowledgment_at(pos):
                    section = SectionType.ACKNOWLEDGMENT
                else:
                    section = SectionType.BODY
                doc.spans.append(
                    Span(
                        span_id=new_id("span"),
                        text=clean,
                        section=section,
                        location=locate(pos),
                        citation_markers=extract_citation_markers(clean),
                        heading_path=heading_path_at(pos),
                        order_index=order,
                    )
                )
                order += 1

        doc.spans.sort(key=lambda s: s.order_index)
        if doc.title is None and doc.spans:
            doc.title = doc.spans[0].text[:120]
        return doc
