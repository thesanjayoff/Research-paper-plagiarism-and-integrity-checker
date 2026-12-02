from nermai.fingerprint.index import InvertedIndex
from nermai.fingerprint.sketch import MinHash, SimHash
from nermai.fingerprint.winnow import fingerprint_tokens, hash_kgram, kgram_hashes, ngram_set, winnow


SQLITE_MAX_INT = 2**63 - 1


def test_hash_kgram_fits_in_sqlite_signed_int64():
    for words in [("a", "b", "c"), ("deep", "learning", "model", "accuracy"), ("x",)]:
        h = hash_kgram(words)
        assert 0 <= h <= SQLITE_MAX_INT


def test_kgram_hashes_count():
    tokens = ["a", "b", "c", "d", "e"]
    hashes = kgram_hashes(tokens, k=3)
    assert len(hashes) == len(tokens) - 3 + 1


def test_winnow_selects_fewer_fingerprints_than_kgrams():
    tokens = [f"tok{i}" for i in range(40)]
    hashes = kgram_hashes(tokens, k=5)
    selected = winnow(hashes, window=4)
    assert 0 < len(selected) <= len(hashes)


def test_winnow_is_deterministic():
    tokens = ["the", "quick", "brown", "fox", "jumps", "over", "the", "lazy", "dog"]
    hashes = kgram_hashes(tokens, k=4)
    a = winnow(hashes, window=4)
    b = winnow(hashes, window=4)
    assert a == b


def test_fingerprint_tokens_matches_identical_passages():
    tokens_a = "the quick brown fox jumps over the lazy dog today".split()
    tokens_b = "the quick brown fox jumps over the lazy dog today".split()
    fp_a = {h for _, h in fingerprint_tokens(tokens_a, k=5, window=4)}
    fp_b = {h for _, h in fingerprint_tokens(tokens_b, k=5, window=4)}
    assert fp_a == fp_b
    assert len(fp_a) > 0


def test_ngram_set_hashes_fit_sqlite_range():
    tokens = "a b c d e f g h".split()
    for h in ngram_set(tokens, n=3):
        assert 0 <= h <= SQLITE_MAX_INT


def test_minhash_similarity_is_higher_for_overlapping_sets():
    mh = MinHash()
    sig_a = mh.signature("the quick brown fox jumps over the lazy dog".split())
    sig_b = mh.signature("the quick brown fox jumps over the lazy dog".split())
    sig_c = mh.signature("completely unrelated text about power grids and forecasting".split())
    sim_same = MinHash.similarity(sig_a, sig_b)
    sim_diff = MinHash.similarity(sig_a, sig_c)
    assert sim_same > sim_diff
    assert sim_same == 1.0


def test_simhash_hamming_similarity_identical_is_one():
    sh = SimHash()
    fp_a = sh.fingerprint("the quick brown fox jumps over the lazy dog".split())
    fp_b = sh.fingerprint("the quick brown fox jumps over the lazy dog".split())
    assert SimHash.hamming_similarity(fp_a, fp_b) == 1.0


def test_inverted_index_roundtrip(tmp_path):
    index = InvertedIndex(tmp_path / "idx.sqlite")
    try:
        index.add_source("src1", "A Source Paper", "demo_corpus")
        tokens = "the quick brown fox jumps over the lazy dog many times today".split()
        index.add_document(
            "src1",
            [("span1", " ".join(tokens), tokens, "body", {"file_path": "x", "char_start": 0})],
        )

        stats = index.stats()
        assert stats["sources"] == 1
        assert stats["spans"] == 1
        assert stats["fingerprints"] > 0

        draft_hashes = [h for _, h in fingerprint_tokens(tokens, k=5, window=4)]
        candidates = index.candidate_sources(draft_hashes)
        assert candidates and candidates[0][0] == "src1"

        span = index.get_span("span1")
        assert span is not None
        assert span.source_id == "src1"

        source = index.get_source("src1")
        assert source["title"] == "A Source Paper"

        sketch_candidates = index.candidate_sources_by_sketch(tokens)
        assert sketch_candidates and sketch_candidates[0][0] == "src1"
    finally:
        index.close()
