from nermai.align import local_align, token_levenshtein_ratio


def test_local_align_identical_sequences_full_similarity():
    tokens = "the quick brown fox jumps over the lazy dog today".split()
    alignments = local_align(tokens, tokens)
    assert alignments
    best = alignments[0]
    assert best.similarity == 1.0
    assert best.aligned_length >= len(tokens) - 1


def test_local_align_finds_shared_substring_inside_noise():
    shared = "deep convolutional neural networks improve image classification accuracy".split()
    a = "some unrelated preamble text here".split() + shared + "more unrelated trailing text".split()
    b = shared
    alignments = local_align(a, b)
    assert alignments
    assert alignments[0].similarity > 0.8


def test_local_align_unrelated_sequences_no_strong_alignment():
    a = "completely unrelated statement about power grids".split()
    b = "an entirely different sentence on marine biology topics".split()
    alignments = local_align(a, b, min_score=50)
    assert alignments == []


def test_local_align_empty_inputs():
    assert local_align([], ["a", "b"]) == []
    assert local_align(["a", "b"], []) == []


def test_token_levenshtein_ratio_identical_is_one():
    tokens = "the quick brown fox".split()
    assert token_levenshtein_ratio(tokens, tokens) == 1.0


def test_token_levenshtein_ratio_partial_overlap():
    a = "the quick brown fox".split()
    b = "the slow brown fox".split()
    ratio = token_levenshtein_ratio(a, b)
    assert 0.5 < ratio < 1.0


def test_token_levenshtein_ratio_empty_both_is_one():
    assert token_levenshtein_ratio([], []) == 1.0
