"""Dense embeddings with fastembed (BAAI/bge-small-en-v1.5, 384 dimensions, ONNX on CPU, no API)."""
from __future__ import annotations

import numpy as np

from askebi import config

MODEL = "BAAI/bge-small-en-v1.5"
DIM = 384
_model = None


def _load():
    global _model
    if _model is None:
        from fastembed import TextEmbedding  # lazy: the model loads once (about 1 s after the first download)

        _model = TextEmbedding(MODEL, cache_dir=str(config.CACHE_DIR / "fastembed"))
    return _model


def embed(texts: list[str], query: bool = False) -> np.ndarray:
    """Unit-normalised float32 vectors. bge models want a query prefix on the query side only."""
    m = _load()
    vecs = list(m.query_embed(texts) if query else m.embed(texts))
    a = np.asarray(vecs, dtype=np.float32)
    n = np.linalg.norm(a, axis=1, keepdims=True)
    return a / np.where(n == 0, 1, n)
