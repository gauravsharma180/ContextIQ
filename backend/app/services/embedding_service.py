"""Embedding providers. One instance is created per process and reused."""
import hashlib
import logging
import re
import threading
from typing import Protocol

import numpy as np

from app.core.config import Settings
from app.core.errors import DependencyUnavailableError

log = logging.getLogger(__name__)


class Embedder(Protocol):
    model_name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    """Local semantic embeddings (default: all-MiniLM-L6-v2, 384 dims).
    The model is loaded lazily on first use and then kept in memory."""

    def __init__(self, model_name: str, dim: int, batch_size: int = 32):
        self.model_name = model_name
        self.dim = dim
        self.batch_size = batch_size
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    try:
                        from sentence_transformers import SentenceTransformer

                        log.info("Loading embedding model %s", self.model_name)
                        model = SentenceTransformer(self.model_name, device="cpu")
                    except Exception as exc:
                        raise DependencyUnavailableError(
                            f"Embedding model '{self.model_name}' could not be loaded."
                        ) from exc
                    actual = model.get_sentence_embedding_dimension()
                    if actual != self.dim:
                        raise DependencyUnavailableError(
                            f"Embedding model produces {actual}-dim vectors but "
                            f"EMBEDDING_DIM is {self.dim}."
                        )
                    self._model = model
        return self._model

    def _encode(self, texts: list[str]) -> list[list[float]]:
        vectors = self._load().encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return vectors.astype(np.float32).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts) if texts else []

    def embed_query(self, text: str) -> list[float]:
        return self._encode([text])[0]


_TOKEN = re.compile(r"[a-z0-9]+")


class HashingEmbedder:
    """Deterministic lexical embedder (feature hashing of words + bigrams).
    No downloads, no semantics: synonyms will not match. Use for tests and
    offline development only."""

    def __init__(self, dim: int):
        self.model_name = f"hashing-v1-{dim}"
        self.dim = dim

    def _vector(self, text: str) -> list[float]:
        tokens = _TOKEN.findall(text.lower())
        features = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        vec = np.zeros(self.dim, dtype=np.float32)
        for feat in features:
            h = int.from_bytes(hashlib.blake2b(feat.encode(), digest_size=8).digest(), "little")
            vec[h % self.dim] += 1.0 if (h >> 63) == 0 else -1.0
        norm = float(np.linalg.norm(vec))
        if norm == 0:
            vec[0] = 1.0
            norm = 1.0
        return (vec / norm).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "hash":
        return HashingEmbedder(settings.embedding_dim)
    return SentenceTransformerEmbedder(
        settings.embedding_model, settings.embedding_dim, settings.embedding_batch_size
    )
