"""Hugging Face sentence embeddings (BAAI/bge-small-en-v1.5, 384 dims)."""
from __future__ import annotations

from functools import lru_cache

from fundsense.config import get_settings

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache
def _model():
    from sentence_transformers import SentenceTransformer  # heavy import, load lazily
    return SentenceTransformer(get_settings().embedding_model)


def embed_passages(texts: list[str]) -> list[list[float]]:
    vecs = _model().encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
    return [v.tolist() for v in vecs]


def embed_query(text: str) -> list[float]:
    name = get_settings().embedding_model.lower()
    prefix = BGE_QUERY_PREFIX if "bge" in name else ("query: " if "e5" in name else "")
    return _model().encode([prefix + text], normalize_embeddings=True)[0].tolist()
