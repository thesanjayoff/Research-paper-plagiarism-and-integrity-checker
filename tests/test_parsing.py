from nermai.models import SectionType
from nermai.parsing.latex import LaTeXParser
from nermai.parsing.plaintext import PlainTextParser


def test_plaintext_parser_splits_paragraphs_and_headings(tmp_path):
    f = tmp_path / "draft.txt"
    f.write_text(
        "Introduction\n\nThis is the first paragraph of the introduction section.\n\n"
        "References\n\n[1] Some Author, \"A paper title,\" 2020.\n",
        encoding="utf-8",
    )
    doc = PlainTextParser().parse(str(f))
    headings = [s for s in doc.spans if s.section == SectionType.HEADING]
    body = [s for s in doc.spans if s.section == SectionType.BODY]
    refs = [s for s in doc.spans if s.section == SectionType.REFERENCE_LIST]
    assert any(h.text == "Introduction" for h in headings)
    assert body and "first paragraph" in body[0].text
    assert refs
    assert doc.reference_entries_raw


def test_plaintext_parser_char_offsets_are_accurate(tmp_path):
    f = tmp_path / "draft.txt"
    content = "Heading\n\nThe quick brown fox jumps over the lazy dog.\n"
    f.write_text(content, encoding="utf-8")
    doc = PlainTextParser().parse(str(f))
    body_span = next(s for s in doc.spans if s.section == SectionType.BODY)
    start = body_span.location.char_start
    assert content[start : start + len(body_span.text)] == body_span.text


def test_latex_parser_extracts_sections(tmp_path):
    f = tmp_path / "paper.tex"
    f.write_text(
        r"""
\documentclass{article}
\begin{document}
\title{A Sample Paper}
\begin{abstract}
This is the abstract of the paper.
\end{abstract}
\section{Introduction}
This is the introduction text of the paper, long enough to be a real paragraph.
\begin{thebibliography}{9}
\bibitem{a} Some Author, "A referenced paper," 2019.
\end{thebibliography}
\end{document}
""",
        encoding="utf-8",
    )
    doc = LaTeXParser().parse(str(f))
    sections = {s.section for s in doc.spans}
    assert SectionType.ABSTRACT in sections
    assert SectionType.HEADING in sections
    assert SectionType.REFERENCE_LIST in sections
    assert doc.title == "A Sample Paper"
