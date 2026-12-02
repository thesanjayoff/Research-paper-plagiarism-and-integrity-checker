from nermai.normalize import (
    fold_case,
    nfkc,
    normalize_for_matching,
    split_sentences,
    strip_zero_width,
    tokenize,
    tokenize_with_offsets,
)


def test_nfkc_folds_fullwidth_forms():
    assert nfkc("ａbc") == "abc"


def test_strip_zero_width_removes_hidden_chars():
    text = "hel​lo"
    assert strip_zero_width(text) == "hello"


def test_fold_case():
    assert fold_case("ABC") == "abc"


def test_tokenize_basic():
    assert tokenize("The quick brown fox.") == ["the", "quick", "brown", "fox"]


def test_tokenize_with_offsets_round_trips_substrings():
    text = "The Quick Brown Fox jumps."
    for tok, start, end in tokenize_with_offsets(text):
        assert text[start:end].lower() == tok


def test_split_sentences_protects_abbreviations():
    text = "See Fig. 3 for details. Also refer to et al. work on this topic."
    sentences = split_sentences(text)
    assert len(sentences) == 2
    assert "Fig. 3" in sentences[0]


def test_normalize_for_matching_is_lowercase_and_stable():
    a = normalize_for_matching("Deep Learning Models Improve Accuracy")
    b = normalize_for_matching("deep learning models improve accuracy")
    assert a.tokens == b.tokens


def test_normalize_for_matching_strips_citation_markers():
    result = normalize_for_matching("This was shown previously [12].")
    assert "12" not in " ".join(result.tokens)
