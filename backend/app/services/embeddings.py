"""Configurable embedding provider abstraction (local, gemini, openai, hash)."""

import hashlib
import math
import re
from functools import lru_cache
from typing import Protocol

import httpx
import numpy as np

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class EmbeddingProvider(Protocol):
    """Protocol for dense embedding backends."""

    model_name: str
    dim: int

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into normalized float vectors."""

    def embed_query(self, query: str) -> list[float]:
        """Embed a single search query."""


def _normalize(vec: list[float]) -> list[float]:
    arr = np.asarray(vec, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm > 0:
        arr = arr / norm
    return arr.tolist()


class HashEmbeddingProvider:
    """Deterministic zero-dependency hash projection embeddings (for fast CI/unit tests)."""

    def __init__(self, dim: int = 384):
        self.model_name = f"hash-bow-{dim}"
        self.dim = dim

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            tokens = _TOKEN_RE.findall(text.lower())
            if not tokens:
                out.append(vec)
                continue
            for tok in tokens:
                digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(digest[:4], "big") % self.dim
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                vec[idx] += sign
            # Also add character 3-grams for partial word matching
            joined = " ".join(tokens)
            for i in range(max(0, len(joined) - 2)):
                tri = joined[i : i + 3]
                digest = hashlib.blake2b(tri.encode("utf-8"), digest_size=4).digest()
                idx = int.from_bytes(digest, "big") % self.dim
                vec[idx] += 0.25
            out.append(_normalize(vec))
        return out

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


class LocalSentenceTransformerProvider:
    """Local sentence-transformers embeddings (default: all-MiniLM-L6-v2, 384-dim)."""

    def __init__(self, model_name: str, dim: int):
        from sentence_transformers import SentenceTransformer

        logger.info("Loading local embedding model '%s'...", model_name)
        self._model = SentenceTransformer(model_name)
        self.model_name = model_name
        self.dim = dim

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vecs = self._model.encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
        return [v.tolist() for v in vecs]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


class GeminiEmbeddingProvider:
    """Google Gemini text-embedding-004 REST provider."""

    def __init__(self, api_key: str, model_name: str = "text-embedding-004", dim: int = 384):
        self.api_key = api_key
        self.model_name = model_name if "embedding" in model_name else "text-embedding-004"
        self.dim = dim

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:batchEmbedContents?key={self.api_key}"
        results: list[list[float]] = []
        for i in range(0, len(texts), 50):
            batch = texts[i : i + 50]
            payload = {
                "requests": [
                    {
                        "model": f"models/{self.model_name}",
                        "content": {"parts": [{"text": t[:8000]}]},
                        "outputDimensionality": self.dim,
                    }
                    for t in batch
                ]
            }
            resp = httpx.post(url, json=payload, timeout=60.0)
            resp.raise_for_status()
            data = resp.json()
            for emb in data.get("embeddings", []):
                results.append(_normalize(emb["values"][: self.dim]))
        return results

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


class OpenAIEmbeddingProvider:
    """OpenAI text-embedding-3-small REST provider."""

    def __init__(self, api_key: str, model_name: str = "text-embedding-3-small", dim: int = 384):
        self.api_key = api_key
        self.model_name = model_name if "embedding" in model_name else "text-embedding-3-small"
        self.dim = dim

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        url = "https://api.openai.com/v1/embeddings"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        results: list[list[float]] = []
        for i in range(0, len(texts), 64):
            batch = [t[:8000] for t in texts[i : i + 64]]
            resp = httpx.post(
                url,
                headers=headers,
                json={"model": self.model_name, "input": batch, "dimensions": self.dim},
                timeout=60.0,
            )
            resp.raise_for_status()
            items = sorted(resp.json()["data"], key=lambda x: x["index"])
            results.extend(_normalize(item["embedding"][: self.dim]) for item in items)
        return results

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    """Instantiate and cache the configured embedding provider with safe fallbacks."""
    provider = settings.EMBEDDING_PROVIDER.lower()
    dim = settings.EMBEDDING_DIM

    if provider == "hash":
        return HashEmbeddingProvider(dim=dim)
    if provider == "gemini" and settings.GEMINI_API_KEY:
        return GeminiEmbeddingProvider(settings.GEMINI_API_KEY, settings.EMBEDDING_MODEL, dim=dim)
    if provider == "openai" and settings.OPENAI_API_KEY:
        return OpenAIEmbeddingProvider(settings.OPENAI_API_KEY, settings.EMBEDDING_MODEL, dim=dim)
    if provider in {"gemini", "openai"}:
        logger.warning(
            "Embedding provider '%s' requested without API key; falling back to local '%s'.",
            provider,
            settings.EMBEDDING_MODEL,
        )
    try:
        return LocalSentenceTransformerProvider(settings.EMBEDDING_MODEL, dim=dim)
    except Exception as exc:
        logger.warning("Failed to load local sentence-transformers (%s); using hash embeddings.", exc)
        return HashEmbeddingProvider(dim=dim)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)
