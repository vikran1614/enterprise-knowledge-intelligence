"""Cross-encoder reranker (ms-marco-MiniLM-L-6-v2) with lazy loading and lexical fallback."""

import re
from functools import lru_cache

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()

_WORD_RE = re.compile(r"[a-z0-9]+")


class CrossEncoderReranker:
    """Wraps sentence-transformers CrossEncoder for top-K reranking."""

    def __init__(self, model_name: str):
        from sentence_transformers import CrossEncoder

        logger.info("Loading cross-encoder reranker '%s'...", model_name)
        self._model = CrossEncoder(model_name)
        self.model_name = model_name

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        pairs = [(query, p[:1800]) for p in passages]
        scores = self._model.predict(pairs, show_progress_bar=False)
        return [float(s) for s in scores]


class LexicalRerankerFallback:
    """Deterministic term-coverage reranker used when CrossEncoder is disabled/unavailable."""

    model_name = "lexical-overlap-fallback"

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        q_tokens = set(_WORD_RE.findall(query.lower()))
        if not q_tokens:
            return [0.0] * len(passages)
        q_bigrams = set(zip(q_tokens, list(q_tokens)[1:], strict=False)) if len(q_tokens) > 1 else set()
        scores: list[float] = []
        for p in passages:
            p_low = p.lower()
            p_tokens = set(_WORD_RE.findall(p_low))
            overlap = len(q_tokens & p_tokens) / max(1, len(q_tokens))
            phrase_bonus = 0.25 if query.lower() in p_low else 0.0
            bigram_bonus = 0.1 if q_bigrams and any(f"{a} {b}" in p_low for a, b in q_bigrams) else 0.0
            scores.append(overlap + phrase_bonus + bigram_bonus)
        return scores


@lru_cache
def get_reranker():
    """Return cached cross-encoder reranker or lexical fallback."""
    if not settings.RERANKER_ENABLED or settings.EMBEDDING_PROVIDER == "hash":
        return LexicalRerankerFallback()
    try:
        return CrossEncoderReranker(settings.RERANKER_MODEL)
    except Exception as exc:
        logger.warning("Cross-encoder load failed (%s); using lexical fallback.", exc)
        return LexicalRerankerFallback()
