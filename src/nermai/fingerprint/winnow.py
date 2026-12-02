"""Our own implementation of winnowing (Schleimer, Wilkerson & Aiken, 2003):
hash every k-gram of tokens, then keep only the minimum hash in each sliding
window of hashes. This guarantees that any shared substring of at least
k + window - 1 tokens produces at least one shared fingerprint, while
selecting far fewer fingerprints than "store every k-gram".
"""
from __future__ import annotations

import hashlib
import struct

_MASK64 = (1 << 64) - 1


def _hash_kgram(gram: tuple[str, ...]) -> int:
    """Deterministic 63-bit hash (stable across runs/processes, unlike hash()).

    Masked to 63 bits (not the full 64) so the value always fits in SQLite's
    signed 64-bit INTEGER column without overflow.
    """
    joined = "\x1f".join(gram).encode("utf-8")
    digest = hashlib.blake2b(joined, digest_size=8).digest()
    return struct.unpack("<Q", digest)[0] & 0x7FFFFFFFFFFFFFFF


def kgram_hashes(tokens: list[str], k: int) -> list[tuple[int, int]]:
    """Returns [(start_token_index, hash)] for every k-gram in `tokens`."""
    n = len(tokens)
    if n < k:
        return []
    return [(i, _hash_kgram(tuple(tokens[i : i + k]))) for i in range(n - k + 1)]


def winnow(hashes: list[tuple[int, int]], window: int) -> list[tuple[int, int]]:
    """Winnowing selection over a list of (position, hash) pairs.

    Within every window of `window` consecutive hashes, keep the minimum;
    if the minimum repeats, keep the rightmost occurrence (standard
    winnowing tie-break, which avoids over-selecting on repetitive text).
    Consecutive duplicate selections are collapsed.
    """
    if not hashes or window <= 1:
        return list(dict.fromkeys(hashes))  # dedupe, preserve order

    selected: list[tuple[int, int]] = []
    last_selected_pos: int | None = None

    for w_start in range(0, len(hashes) - window + 1):
        window_slice = hashes[w_start : w_start + window]
        min_pos, min_hash = window_slice[0]
        for pos, h in window_slice[1:]:
            if h <= min_hash:
                min_pos, min_hash = pos, h
        if min_pos != last_selected_pos:
            selected.append((min_pos, min_hash))
            last_selected_pos = min_pos

    return selected


def fingerprint_tokens(tokens: list[str], k: int, window: int) -> list[tuple[int, int]]:
    """Convenience: k-gram hash + winnow in one call. Returns [(start_token_index, hash)]."""
    return winnow(kgram_hashes(tokens, k), window)


def ngram_set(tokens: list[str], n: int) -> set[int]:
    """All distinct n-gram hashes in `tokens` (unwinnowed - used for document-frequency stats)."""
    return {h for _, h in kgram_hashes(tokens, n)}


def hash_kgram(gram: tuple[str, ...]) -> int:
    return _hash_kgram(gram)
