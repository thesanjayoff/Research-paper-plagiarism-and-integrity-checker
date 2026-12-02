from nermai.boilerplate import BoilerplateFilter
from nermai.classify import classify_match
from nermai.fingerprint.index import InvertedIndex
from nermai.models import MatchMethod, MatchType, SectionType, SourceLocation, Span


def _span(text="Some draft text here.", citation_markers=None, is_quoted=False):
    return Span(
        span_id="span1",
        text=text,
        section=SectionType.BODY,
        location=SourceLocation(file_path="draft.txt", char_start=0, char_end=len(text)),
        citation_markers=citation_markers or [],
        is_quoted=is_quoted,
    )


def test_boilerplate_filter_catches_seed_phrase(tmp_path):
    index = InvertedIndex(tmp_path / "idx.sqlite")
    try:
        bf = BoilerplateFilter(index, total_indexed_docs=10)
        report = bf.evaluate(
            matched_tokens="in this paper we propose a new method".split(),
            matched_text="In this paper we propose a new method for solving this problem.",
        )
        assert report.is_common_phrase
        assert report.matched_seed_phrases
    finally:
        index.close()


def test_boilerplate_filter_not_flagged_for_specific_text(tmp_path):
    index = InvertedIndex(tmp_path / "idx.sqlite")
    try:
        bf = BoilerplateFilter(index, total_indexed_docs=10)
        report = bf.evaluate(
            matched_tokens="federated learning reduces communication overhead across edge devices".split(),
            matched_text="Federated learning reduces communication overhead across edge devices.",
        )
        assert not report.is_common_phrase
    finally:
        index.close()


def test_boilerplate_filter_doc_frequency_based_detection(tmp_path):
    index = InvertedIndex(tmp_path / "idx.sqlite")
    try:
        bf = BoilerplateFilter(index, total_indexed_docs=5)
        tokens = "widely shared template phrasing appears in every document here".split()
        ngrams = bf.record_document(tokens)
        # Pretend this n-gram set shows up in all 5 indexed documents.
        index.record_ngram_document_frequencies([ngrams] * 5)
        report = bf.evaluate(matched_tokens=tokens, matched_text=" ".join(tokens))
        assert report.is_common_phrase
        assert report.coverage_ratio == 1.0
    finally:
        index.close()


def test_classify_match_self_overlap_takes_priority():
    match_type, confidence, rationale = classify_match(
        _span(), similarity=0.95, method=MatchMethod.LEXICAL_ALIGNMENT, source_collection="my_earlier_papers"
    )
    assert match_type == MatchType.SELF_OVERLAP
    assert "own earlier papers" in rationale


def test_classify_match_quoted_and_cited():
    span = _span(citation_markers=["[3]"], is_quoted=True)
    match_type, _, _ = classify_match(
        span, similarity=0.95, method=MatchMethod.LEXICAL_ALIGNMENT, source_collection="demo_corpus"
    )
    assert match_type == MatchType.QUOTED_CITED


def test_classify_match_uncited_verbatim():
    span = _span()
    match_type, confidence, rationale = classify_match(
        span, similarity=0.95, method=MatchMethod.LEXICAL_ALIGNMENT, source_collection="demo_corpus"
    )
    assert match_type == MatchType.UNCITED_VERBATIM
    assert confidence > 0.5


def test_classify_match_cited_paraphrase_when_citation_present_but_not_verbatim():
    span = _span(citation_markers=["[3]"])
    match_type, _, _ = classify_match(
        span, similarity=0.6, method=MatchMethod.LEXICAL_ALIGNMENT, source_collection="demo_corpus"
    )
    assert match_type == MatchType.CITED_PARAPHRASE


def test_classify_match_semantic_uncited_paraphrase():
    span = _span()
    match_type, _, _ = classify_match(
        span, similarity=0.65, method=MatchMethod.SEMANTIC, source_collection="demo_corpus"
    )
    assert match_type == MatchType.UNCITED_PARAPHRASE


def test_classify_match_own_reference_overlap():
    span = _span()
    match_type, _, _ = classify_match(
        span, similarity=0.7, method=MatchMethod.LEXICAL_ALIGNMENT, source_collection="my_references"
    )
    assert match_type == MatchType.OWN_REFERENCE_OVERLAP


def test_classify_match_weak_signal_is_unclear():
    span = _span()
    match_type, _, _ = classify_match(
        span, similarity=0.2, method=MatchMethod.LEXICAL_ALIGNMENT, source_collection="demo_corpus"
    )
    assert match_type == MatchType.UNCLEAR
