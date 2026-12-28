"""Find similar past change requests: keyword search (BM25) and embedding search (FAISS).

Both classes have the same interface, `search(query, k)`, which returns a list of
(cr_id, score) pairs, best first. Scores are only comparable within one method.
"""
from pathlib import Path

import faiss
import numpy as np
import pandas as pd
from rank_bm25 import BM25Okapi

from eca.text import clean, tokenize

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def load_change_requests(path=DATA_DIR / "change_requests.csv"):
    return pd.read_csv(path, dtype=str).fillna("")


def document_texts(crs):
    """Title and description: what is known when a request is raised. Outcomes are not searched,
    because a new request does not have one yet."""
    return [f"{title}. {description}".strip(" .") for title, description in zip(crs["title"], crs["description"])]


class KeywordSearch:
    """BM25: scores documents by shared words, weighting rare words higher."""

    def __init__(self, crs):
        self.ids = list(crs["cr_id"])
        self.bm25 = BM25Okapi([tokenize(text) for text in document_texts(crs)])

    def search(self, query, k=5):
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self.bm25.get_scores(tokens)
        top = np.argsort(-scores, kind="stable")[:k]
        # A score of 0 means no shared words, so it is not a match at all.
        return [(self.ids[i], float(scores[i])) for i in top if scores[i] > 0]


class EmbeddingSearch:
    """Embeds texts as vectors and finds the nearest ones by cosine similarity."""

    def __init__(self, crs, model=None):
        if model is None:
            from sentence_transformers import SentenceTransformer  # slow import, only when needed
            model = SentenceTransformer(MODEL_NAME)
        self.model = model
        self.ids = list(crs["cr_id"])
        vectors = self._embed([clean(text) for text in document_texts(crs)])
        # Exact search. With normalised vectors, inner product equals cosine similarity.
        # Approximate indexes (IVF, HNSW) only pay off at millions of vectors.
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)

    def _embed(self, texts):
        vectors = self.model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
        return vectors.astype("float32")

    def search(self, query, k=5):
        text = clean(query)
        if not text:
            return []
        scores, rows = self.index.search(self._embed([text]), k)
        return [(self.ids[i], float(s)) for i, s in zip(rows[0], scores[0]) if i != -1]
