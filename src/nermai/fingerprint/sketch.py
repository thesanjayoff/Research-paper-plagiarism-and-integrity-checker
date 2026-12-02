"""Document-level sketches (MinHash, SimHash) for cheap candidate retrieval
before the expensive per-span fingerprint lookup and alignment. Implemented
from scratch: no datasketch/simhash library dependency.
"""
from __future__ import annotations

import hashlib
import random
import struct

_MERSENNE_PRIME = (1 << 61) - 1


def _shingle_hash(shingle: str) -> int:
    # Masked to 63 bits so downstream SQLite storage (signed 64-bit INTEGER) never overflows.
    return struct.unpack("<Q", hashlib.blake2b(shingle.encode("utf-8"), digest_size=8).digest())[0] & 0x7FFFFFFFFFFFFFFF


class MinHash:
    """Classic MinHash: num_hashes independent (a*x + b mod p) permutations
    over the set of shingle hashes; the signature is the per-permutation
    minimum. Jaccard similarity is estimated by signature agreement.
    """

    def __init__(self, num_hashes: int = 64, seed: int = 1337):
        rng = random.Random(seed)
        self.num_hashes = num_hashes
        self.a = [rng.randrange(1, _MERSENNE_PRIME) for _ in range(num_hashes)]
        self.b = [rng.randrange(0, _MERSENNE_PRIME) for _ in range(num_hashes)]

    def signature(self, tokens: list[str], shingle_size: int = 3) -> tuple[int, ...]:
        shingles = {
            " ".join(tokens[i : i + shingle_size]) for i in range(max(0, len(tokens) - shingle_size + 1))
        }
        if not shingles:
            shingles = {" ".join(tokens)} if tokens else {""}
        hashes = [_shingle_hash(s) for s in shingles]
        sig = []
        for a, b in zip(self.a, self.b):
            sig.append(min((a * h + b) % _MERSENNE_PRIME for h in hashes))
        return tuple(sig)

    @staticmethod
    def similarity(sig_a: tuple[int, ...], sig_b: tuple[int, ...]) -> float:
        if not sig_a or not sig_b:
            return 0.0
        agree = sum(1 for x, y in zip(sig_a, sig_b) if x == y)
        return agree / len(sig_a)


class SimHash:
    """b-bit SimHash over weighted shingles: a fast approximate fingerprint
    whose Hamming distance correlates with cosine similarity of the shingle
    sets, used to pre-filter obviously-dissimilar documents cheaply.
    """

    def __init__(self, bits: int = 63):
        self.bits = bits

    def fingerprint(self, tokens: list[str], shingle_size: int = 4) -> int:
        shingles = [" ".join(tokens[i : i + shingle_size]) for i in range(max(0, len(tokens) - shingle_size + 1))]
        if not shingles:
            shingles = [" ".join(tokens)] if tokens else [""]
        acc = [0] * self.bits
        for s in shingles:
            h = _shingle_hash(s)
            for bit in range(self.bits):
                acc[bit] += 1 if (h >> bit) & 1 else -1
        fp = 0
        for bit in range(self.bits):
            if acc[bit] > 0:
                fp |= 1 << bit
        return fp

    @staticmethod
    def hamming_similarity(a: int, b: int, bits: int = 63) -> float:
        distance = bin(a ^ b).count("1")
        return 1.0 - (distance / bits)
