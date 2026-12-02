"""Sentence/paragraph embeddings for paraphrase candidate retrieval.

Uses sentence-transformers if it is installed (`pip install nermai[semantic]`);
otherwise falls back to a dependency-light "semantic-lite" bag-of-hashed-words
vectorizer (scikit-learn's HashingVectorizer + TF-IDF-style reweighting).
The fallback is deliberately labelled lower-confidence everywhere it is used
- it catches heavy word-substitution paraphrase reasonably well, but not
real cross-sentence-structure rewrites the way a trained sentence encoder does.
"""
from __future__ import annotations

import numpy as np

from nermai.normalize import STOPWORDS

_ST_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


class Embedder:
    def __init__(self):
        self.backend = "lite"
        self._model = None
        self._vectorizer = None
        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(_ST_MODEL_NAME)
            self.backend = "sentence-transformers"
        except Exception:
            from sklearn.feature_extraction.text import HashingVectorizer

            self._vectorizer = HashingVectorizer(
                n_features=1024, alternate_sign=False, norm="l2", ngram_range=(1, 1), binary=True
            )
            self.backend = "lite"

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1))
        if self.backend == "sentence-transformers":
            return np.asarray(self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False))
        cleaned = [" ".join(w for w in t.split() if w.lower() not in STOPWORDS) for t in texts]
        matrix = self._vectorizer.transform(cleaned)
        return matrix.toarray()

    @property
    def is_full_quality(self) -> bool:
        return self.backend == "sentence-transformers"
