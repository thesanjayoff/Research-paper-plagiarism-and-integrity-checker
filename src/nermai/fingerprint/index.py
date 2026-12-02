"""A local, file-backed inverted index over winnowed k-gram fingerprints,
plus per-document MinHash/SimHash sketches for fast candidate retrieval.

Backed by SQLite (stdlib) rather than an in-memory structure or a bespoke
binary format, so it scales past what fits in RAM and survives restarts
without pulling in an external database dependency. Only fingerprints,
short display snippets, and metadata are stored - never full source text,
per the "snippet-only" redistribution principle.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from nermai.fingerprint.sketch import MinHash, SimHash
from nermai.fingerprint.winnow import fingerprint_tokens

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    title TEXT,
    collection TEXT,
    url TEXT,
    doi TEXT,
    licence TEXT,
    year TEXT,
    field TEXT,
    added_at TEXT
);

CREATE TABLE IF NOT EXISTS spans (
    span_id TEXT PRIMARY KEY,
    source_id TEXT,
    snippet TEXT,
    section TEXT,
    location TEXT,
    token_count INTEGER
);

CREATE TABLE IF NOT EXISTS fingerprints (
    hash INTEGER NOT NULL,
    source_id TEXT NOT NULL,
    span_id TEXT NOT NULL,
    token_pos INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fp_hash ON fingerprints(hash);

CREATE TABLE IF NOT EXISTS doc_sketches (
    source_id TEXT PRIMARY KEY,
    minhash TEXT,
    simhash INTEGER
);

CREATE TABLE IF NOT EXISTS ngram_df (
    ngram_hash INTEGER PRIMARY KEY,
    doc_frequency INTEGER NOT NULL
);
"""


@dataclass
class SpanRecord:
    span_id: str
    source_id: str
    snippet: str
    section: str
    location: dict
    token_count: int


class InvertedIndex:
    def __init__(self, path: str | Path, kgram_size: int = 5, winnow_window: int = 4):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.k = kgram_size
        self.window = winnow_window
        self._minhash = MinHash()
        self._simhash = SimHash()
        self.conn = sqlite3.connect(str(self.path))
        self.conn.executescript(_SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------------
    def add_source(
        self,
        source_id: str,
        title: str,
        collection: str,
        url: str | None = None,
        doi: str | None = None,
        licence: str | None = None,
        year: str | None = None,
        field: str | None = None,
    ) -> None:
        import datetime

        self.conn.execute(
            "INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?,?,?,?)",
            (source_id, title, collection, url, doi, licence, year, field, datetime.datetime.now(datetime.timezone.utc).isoformat()),
        )

    def add_document(
        self,
        source_id: str,
        spans: Iterable[tuple[str, str, list[str], str, dict]],
        max_snippet_chars: int = 400,
    ) -> None:
        """spans: iterable of (span_id, text, tokens, section, location_dict)."""
        all_tokens: list[str] = []
        span_rows = []
        fp_rows = []

        for span_id, text, tokens, section, location in spans:
            all_tokens.extend(tokens)
            span_rows.append(
                (span_id, source_id, text[:max_snippet_chars], section, json.dumps(location), len(tokens))
            )
            for pos, h in fingerprint_tokens(tokens, self.k, self.window):
                fp_rows.append((h, source_id, span_id, pos))

        self.conn.executemany("INSERT OR REPLACE INTO spans VALUES (?,?,?,?,?,?)", span_rows)
        self.conn.executemany("INSERT INTO fingerprints VALUES (?,?,?,?)", fp_rows)

        minhash_sig = self._minhash.signature(all_tokens)
        simhash_fp = self._simhash.fingerprint(all_tokens)
        self.conn.execute(
            "INSERT OR REPLACE INTO doc_sketches VALUES (?,?,?)",
            (source_id, json.dumps(minhash_sig), simhash_fp),
        )
        self.conn.commit()

    # ------------------------------------------------------------------
    def lookup_hashes(self, hashes: list[int], chunk: int = 500) -> dict[int, list[tuple[str, str, int]]]:
        """hash -> [(source_id, span_id, token_pos)]."""
        result: dict[int, list[tuple[str, str, int]]] = {}
        unique = list(set(hashes))
        for i in range(0, len(unique), chunk):
            batch = unique[i : i + chunk]
            placeholders = ",".join("?" * len(batch))
            cur = self.conn.execute(
                f"SELECT hash, source_id, span_id, token_pos FROM fingerprints WHERE hash IN ({placeholders})",
                batch,
            )
            for h, source_id, span_id, token_pos in cur.fetchall():
                result.setdefault(h, []).append((source_id, span_id, token_pos))
        return result

    def candidate_sources(self, draft_hashes: list[int], top_n: int = 25) -> list[tuple[str, int]]:
        """Ranks indexed source documents by shared-fingerprint count (fast candidate retrieval)."""
        hits = self.lookup_hashes(draft_hashes)
        counter: Counter[str] = Counter()
        for matches in hits.values():
            for source_id, _span_id, _pos in matches:
                counter[source_id] += 1
        return counter.most_common(top_n)

    def candidate_sources_by_sketch(self, draft_tokens: list[str], top_n: int = 25) -> list[tuple[str, float]]:
        """Even cheaper pre-filter via SimHash Hamming similarity, for very large corpora."""
        target = self._simhash.fingerprint(draft_tokens)
        cur = self.conn.execute("SELECT source_id, simhash FROM doc_sketches")
        scored = [
            (source_id, SimHash.hamming_similarity(target, simhash))
            for source_id, simhash in cur.fetchall()
        ]
        scored.sort(key=lambda x: -x[1])
        return scored[:top_n]

    def get_span(self, span_id: str) -> SpanRecord | None:
        cur = self.conn.execute(
            "SELECT span_id, source_id, snippet, section, location, token_count FROM spans WHERE span_id=?",
            (span_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return SpanRecord(row[0], row[1], row[2], row[3], json.loads(row[4]), row[5])

    def get_source(self, source_id: str) -> dict | None:
        cur = self.conn.execute(
            "SELECT source_id, title, collection, url, doi, licence, year, field FROM sources WHERE source_id=?",
            (source_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        keys = ["source_id", "title", "collection", "url", "doi", "licence", "year", "field"]
        return dict(zip(keys, row))

    def spans_for_source(self, source_id: str) -> list[SpanRecord]:
        cur = self.conn.execute(
            "SELECT span_id, source_id, snippet, section, location, token_count FROM spans WHERE source_id=?",
            (source_id,),
        )
        return [SpanRecord(*row[:4], json.loads(row[4]), row[5]) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    def record_ngram_document_frequencies(self, ngram_hashes_per_doc: Iterable[set[int]]) -> None:
        """Used by the boilerplate filter: how many *distinct documents* contain each n-gram hash."""
        counter: Counter[int] = Counter()
        for doc_hashes in ngram_hashes_per_doc:
            for h in doc_hashes:
                counter[h] += 1
        self.conn.executemany(
            """INSERT INTO ngram_df(ngram_hash, doc_frequency) VALUES (?, ?)
               ON CONFLICT(ngram_hash) DO UPDATE SET doc_frequency = doc_frequency + excluded.doc_frequency""",
            list(counter.items()),
        )
        self.conn.commit()

    def document_frequency(self, ngram_hash: int) -> int:
        cur = self.conn.execute("SELECT doc_frequency FROM ngram_df WHERE ngram_hash=?", (ngram_hash,))
        row = cur.fetchone()
        return row[0] if row else 0

    def stats(self) -> dict:
        n_sources = self.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        n_spans = self.conn.execute("SELECT COUNT(*) FROM spans").fetchone()[0]
        n_fps = self.conn.execute("SELECT COUNT(*) FROM fingerprints").fetchone()[0]
        by_collection = dict(
            self.conn.execute("SELECT collection, COUNT(*) FROM sources GROUP BY collection").fetchall()
        )
        return {
            "sources": n_sources,
            "spans": n_spans,
            "fingerprints": n_fps,
            "by_collection": by_collection,
            "db_size_bytes": self.path.stat().st_size if self.path.exists() else 0,
        }
