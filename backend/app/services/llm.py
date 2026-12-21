
"""Configurable LLM provider abstraction (extractive, gemini, openai, anthropic)."""

import re
from functools import lru_cache
from typing import Protocol

import httpx

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()

_WORD_RE = re.compile(r"[a-zA-Z0-9]+")
_SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_STOPWORDS = {
    "the", "a", "an", "and", "or", "is", "are", "was", "were", "in", "on",
    "of", "to", "for", "with", "at", "by", "from", "what", "when", "where",
    "who", "how", "why", "does", "do", "did", "can", "could", "should",
    "would", "this", "that", "these", "those", "their", "our", "your",
    "have", "has", "had", "be", "been", "being", "about", "tell", "give",
    "show", "me", "please", "find",
}


class LLMProvider(Protocol):
    """Protocol implemented by all generative LLM providers."""

    model_name: str

    def generate(
        self, system_prompt: str, user_prompt: str, *, temperature: float = 0.1
    ) -> str:
        """Return a completion string."""


class ExtractiveGroundedLLM:
    """Local grounded synthesizer operating on retrieved evidence blocks."""

    model_name = "local-extractive-synthesizer"

    _EVIDENCE_RE = re.compile(
        r'<evidence\s+id="([^"]+)"\s+document="([^"]+)"\s+page="([^"]+)"\s+section="([^"]*)">\s*(.*?)\s*</evidence>',
        re.DOTALL,
    )
    _QUESTION_RE = re.compile(r"Question:\s*(.+)$", re.DOTALL | re.IGNORECASE)

    def generate(
        self, system_prompt: str, user_prompt: str, *, temperature: float = 0.1
    ) -> str:
        _ = (system_prompt, temperature)
        blocks = self._EVIDENCE_RE.findall(user_prompt)

        if not blocks:
            return "I could not find this in the documents you have access to."

        q_match = self._QUESTION_RE.search(user_prompt)
        question = q_match.group(1).strip() if q_match else user_prompt[-300:]
        question = question.splitlines()[0].strip()

        q_tokens = {
            w.lower()
            for w in _WORD_RE.findall(question)
            if len(w) >= 2 and w.lower() not in _STOPWORDS
        }

        scored: list[tuple[float, str, str, str]] = []
        seen_text: set[str] = set()

        for _cid, doc_title, page_num, _section, body in blocks:
            body_clean = body.strip()

            if "|" in body_clean and "---" in body_clean:
                lines = [ln.strip() for ln in body_clean.splitlines() if ln.strip()]
                data_lines = [ln for ln in lines[2:] if ln.startswith("|")]

                for row in data_lines:
                    norm = row.lower()
                    if norm in seen_text:
                        continue

                    r_tokens = {
                        w.lower() for w in _WORD_RE.findall(norm)
                    }
                    overlap = (
                        len(q_tokens & r_tokens) / max(1, len(q_tokens))
                        if q_tokens else 0.1
                    )

                    if overlap > 0:
                        seen_text.add(norm)
                        cells = [
                            c.strip() for c in row.strip("|").split("|")
                        ]
                        headers = [
                            c.strip() for c in lines[0].strip("|").split("|")
                        ] if lines else []

                        if headers and len(headers) == len(cells):
                            summary = ", ".join(
                                f"{h}: {v}"
                                for h, v in zip(headers, cells, strict=False)
                                if v
                            )
                        else:
                            summary = ", ".join(c for c in cells if c)

                        scored.append(
                            (overlap + 0.15, summary, doc_title, page_num)
                        )
                continue

            for sent in _SENT_RE.split(body_clean):
                s = re.sub(r"\s+", " ", sent).strip(" -*•")

                if len(s) < 18 or s.startswith("[FILTERED"):
                    continue

                norm = s.lower()[:120]
                if norm in seen_text:
                    continue

                s_tokens = {
                    w.lower() for w in _WORD_RE.findall(s.lower())
                }

                if not s_tokens:
                    continue

                overlap = (
                    len(q_tokens & s_tokens) / max(1, len(q_tokens))
                    if q_tokens else 0.15
                )
                numeric_bonus = 0.05 if re.search(r"\d", s) else 0.0

                if overlap > 0 or len(scored) < 2:
                    seen_text.add(norm)
                    scored.append(
                        (overlap + numeric_bonus, s, doc_title, page_num)
                    )

        if not scored:
            return "I could not find this in the documents you have access to."

        scored.sort(key=lambda x: x[0], reverse=True)
        top = [item for item in scored if item[0] >= 0.12][:4]

        if not top:
            top = scored[:2]

        lines_out = []
        for _score, text, doc_title, page_num in top:
            clean = text.rstrip(".")
            lines_out.append(f"{clean}. [{doc_title}, p. {page_num}]")

        return "\n".join(lines_out)


class GeminiLLM:
    """Google Gemini REST LLM provider."""

    def __init__(self, api_key: str, model_name: str = "gemini-2.0-flash"):
        self.api_key = api_key
        self.model_name = model_name

    def generate(
        self, system_prompt: str, user_prompt: str, *, temperature: float = 0.1
    ) -> str:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent?key={self.api_key}"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": 1200,
            },
        }

        resp = httpx.post(url, json=payload, timeout=60.0)
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []

        if not candidates:
            return "I could not find this in the documents you have access to."

        parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts).strip()


class OpenAILLM:
    """OpenAI Chat Completions REST LLM provider."""

    def __init__(self, api_key: str, model_name: str = "gpt-4o-mini"):
        self.api_key = api_key
        self.model_name = (
            model_name
            if "gpt" in model_name or "o1" in model_name or "o3" in model_name
            else "gpt-4o-mini"
        )

    def generate(
        self, system_prompt: str, user_prompt: str, *, temperature: float = 0.1
    ) -> str:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {
            "model": self.model_name,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        resp = httpx.post(
            url, headers=headers, json=payload, timeout=60.0
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()


class AnthropicLLM:
    """Anthropic Messages REST LLM provider."""

    def __init__(
        self, api_key: str, model_name: str = "claude-3-5-sonnet-latest"
    ):
        self.api_key = api_key
        self.model_name = (
            model_name if "claude" in model_name
            else "claude-3-5-sonnet-latest"
        )

    def generate(
        self, system_prompt: str, user_prompt: str, *, temperature: float = 0.1
    ) -> str:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": self.model_name,
            "max_tokens": 1200,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }

        resp = httpx.post(
            url, headers=headers, json=payload, timeout=60.0
        )
        resp.raise_for_status()
        blocks = resp.json().get("content", [])
        return "".join(
            b.get("text", "") for b in blocks if b.get("type") == "text"
        ).strip()


@lru_cache
def get_llm_provider() -> LLMProvider:
    """Return configured LLM provider with safe extractive fallback."""

    provider = settings.LLM_PROVIDER.lower()

    if provider == "gemini" and settings.GEMINI_API_KEY:
        return GeminiLLM(settings.GEMINI_API_KEY, settings.LLM_MODEL)

    if provider == "openai" and settings.OPENAI_API_KEY:
        return OpenAILLM(settings.OPENAI_API_KEY, settings.LLM_MODEL)

    if provider == "anthropic" and settings.ANTHROPIC_API_KEY:
        return AnthropicLLM(settings.ANTHROPIC_API_KEY, settings.LLM_MODEL)

    if provider != "extractive":
        logger.warning(
            "LLM provider '%s' configured without API key; falling back to local extractive synthesizer.",
            provider,
        )

    return ExtractiveGroundedLLM()
