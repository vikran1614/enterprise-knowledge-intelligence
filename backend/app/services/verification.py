"""Evidence verification engine checking claim-to-citation entailment."""

import json
import re
from dataclasses import dataclass, field

from app.services.llm import LLMProvider, get_llm_provider
from app.services.retrieval import RetrievedChunk

_CITATION_RE = re.compile(r"\[([^,\]]+),\s*p\.\s*(\d+)\]")
_CLAIM_SPLIT_RE = re.compile(r"(?:\n+|(?<=[.!?])\s+(?=[A-Z]))")
_WORD_RE = re.compile(r"[a-zA-Z0-9]+")
_NUM_RE = re.compile(r"\b\d[\d,./%-]*\b")

_STOPWORDS = {
    "the", "a", "an", "and", "or", "is", "are", "was", "were", "in", "on", "of",
    "to", "for", "with", "at", "by", "from", "this", "that", "these", "those",
    "be", "been", "being", "as", "it", "its", "has", "have", "had", "can", "will",
    "may", "should", "would", "could", "also", "all", "any", "not", "no",
}
_NEGATIONS = {"not", "no", "never", "cannot", "prohibited", "forbidden", "excluded", "none"}

INSUFFICIENT_PHRASE = "I could not find this in the documents you have access to."


@dataclass
class VerifiedClaim:
    """Verification outcome for a single extracted claim."""

    claim_text: str
    label: str  # Supported | Partially | Unsupported
    confidence: float
    evidence_chunk_id: str | None = None
    doc_title: str | None = None
    page_number: int | None = None
    rationale: str = ""


@dataclass
class VerificationSummary:
    """Aggregate verification outcome over a generated answer."""

    status: str  # Verified | Partially Verified | Unverified | No Evidence
    confidence: float
    faithfulness_score: float
    claims: list[VerifiedClaim] = field(default_factory=list)
    verified_answer: str = ""
    stripped_count: int = 0


def split_claims(answer: str) -> list[str]:
    """Split a grounded answer into atomic verifiable claim sentences."""
    if not answer or INSUFFICIENT_PHRASE.lower() in answer.lower():
        return []
    raw_parts = _CLAIM_SPLIT_RE.split(answer.strip())
    claims: list[str] = []
    for part in raw_parts:
        clean = part.strip(" -*•\t")
        if len(clean) >= 12:
            claims.append(clean)
    return claims


def _content_tokens(text: str) -> set[str]:
    return {w.lower() for w in _WORD_RE.findall(text) if len(w) >= 2 and w.lower() not in _STOPWORDS}


def _match_cited_chunk(claim: str, chunks: list[RetrievedChunk]) -> RetrievedChunk | None:
    """Find the chunk referenced by an inline [Doc Title, p. N] citation in the claim."""
    match = _CITATION_RE.search(claim)
    if match:
        doc_name = match.group(1).strip().lower()
        page_num = int(match.group(2))
        for c in chunks:
            if c.page_number == page_num and (
                doc_name in c.doc_title.lower() or c.doc_title.lower() in doc_name
            ):
                return c
        for c in chunks:
            if doc_name in c.doc_title.lower() or c.doc_title.lower() in doc_name:
                return c
    return None


def _lexical_entailment(claim_text: str, evidence_text: str) -> tuple[str, float, str]:
    """Deterministic claim-to-evidence entailment check (words, numbers, negation polarity)."""
    claim_stripped = _CITATION_RE.sub("", claim_text).strip()
    c_tokens = _content_tokens(claim_stripped)
    # Also support Markdown table key: value flattening
    ev_normalized = evidence_text.replace("|", " ").replace("---", " ")
    e_tokens = _content_tokens(ev_normalized)

    if not c_tokens:
        return "Partially", 0.5, "Insufficient content terms to score."

    overlap_ratio = len(c_tokens & e_tokens) / len(c_tokens)

    # Numeric precision check: numbers in claim must appear in evidence
    c_nums = set(_NUM_RE.findall(claim_stripped))
    e_nums = set(_NUM_RE.findall(ev_normalized))
    num_match = (len(c_nums & e_nums) / len(c_nums)) if c_nums else 1.0

    # Polarity/negation check
    c_neg = bool(set(_WORD_RE.findall(claim_stripped.lower())) & _NEGATIONS)
    e_neg = bool(set(_WORD_RE.findall(ev_normalized.lower())) & _NEGATIONS)
    neg_penalty = 0.25 if (c_neg and not e_neg and overlap_ratio > 0.4) else 0.0

    score = max(0.0, min(1.0, (0.72 * overlap_ratio) + (0.28 * num_match) - neg_penalty))

    if c_nums and num_match < 1.0:
        label = "Partially" if overlap_ratio >= 0.55 else "Unsupported"
        rationale = f"Numeric mismatch: {sorted(c_nums - e_nums)} not found in cited evidence."
    elif score >= 0.68:
        label = "Supported"
        rationale = f"{round(overlap_ratio * 100)}% key-term coverage and numeric consistency confirmed."
    elif score >= 0.40:
        label = "Partially"
        rationale = f"Partial lexical overlap ({round(overlap_ratio * 100)}%) with cited passage."
    else:
        label = "Unsupported"
        rationale = f"Low evidence entailment ({round(overlap_ratio * 100)}% term overlap)."

    return label, round(score, 3), rationale


def _llm_entailment(llm: LLMProvider, claim: str, evidence: str) -> tuple[str, float, str] | None:
    """Use configured cloud LLM as an entailment judge; return None on parse/API failure."""
    if llm.model_name == "local-extractive-synthesizer":
        return None
    sys_prompt = (
        "You are a strict factual entailment verifier. Given a CLAIM and EVIDENCE, output ONLY valid JSON: "
        '{"label": "Supported" | "Partially" | "Unsupported", "confidence": 0.0..1.0, "rationale": "short reason"}.'
    )
    user_prompt = f"CLAIM:\n{claim}\n\nEVIDENCE:\n{evidence[:2000]}"
    try:
        raw = llm.generate(sys_prompt, user_prompt, temperature=0.0)
        start = raw.find("{")
        end = raw.rfind("}")
        if start == -1 or end == -1:
            return None
        parsed = json.loads(raw[start : end + 1])
        label = parsed.get("label", "Partially")
        if label not in {"Supported", "Partially", "Unsupported"}:
            label = "Partially"
        conf = max(0.0, min(1.0, float(parsed.get("confidence", 0.7))))
        return label, round(conf, 3), str(parsed.get("rationale", "Verified by LLM judge."))
    except Exception:
        return None


def verify_answer(
    answer: str,
    chunks: list[RetrievedChunk],
    *,
    strip_unsupported: bool = True,
    use_llm_judge: bool = True,
) -> VerificationSummary:
    """Verify every claim in a generated answer against its cited evidence chunk."""
    if not answer or INSUFFICIENT_PHRASE.lower() in answer.lower() or not chunks:
        return VerificationSummary(
            status="No Evidence",
            confidence=1.0 if INSUFFICIENT_PHRASE.lower() in (answer or "").lower() else 0.0,
            faithfulness_score=1.0 if INSUFFICIENT_PHRASE.lower() in (answer or "").lower() else 0.0,
            claims=[],
            verified_answer=answer or INSUFFICIENT_PHRASE,
            stripped_count=0,
        )

    claims_text = split_claims(answer)
    if not claims_text:
        return VerificationSummary(
            status="No Evidence",
            confidence=0.0,
            faithfulness_score=0.0,
            claims=[],
            verified_answer=answer,
        )

    llm = get_llm_provider() if use_llm_judge else None
    verified_claims: list[VerifiedClaim] = []
    kept_lines: list[str] = []
    stripped = 0

    for claim in claims_text:
        best_chunk = _match_cited_chunk(claim, chunks)
        best_label = "Unsupported"
        best_conf = 0.0
        best_rationale = "No matching cited evidence found."

        if best_chunk is not None:
            llm_res = _llm_entailment(llm, claim, best_chunk.content) if llm else None
            if llm_res:
                best_label, best_conf, best_rationale = llm_res
            else:
                best_label, best_conf, best_rationale = _lexical_entailment(claim, best_chunk.content)
        else:
            # Check all retrieved chunks in case citation was omitted or slightly mismatched
            for cand in chunks:
                lbl, conf, rat = _lexical_entailment(claim, cand.content)
                if conf > best_conf:
                    best_chunk, best_label, best_conf, best_rationale = cand, lbl, conf, rat

        verified_claims.append(
            VerifiedClaim(
                claim_text=claim,
                label=best_label,
                confidence=best_conf,
                evidence_chunk_id=str(best_chunk.chunk_id) if best_chunk else None,
                doc_title=best_chunk.doc_title if best_chunk else None,
                page_number=best_chunk.page_number if best_chunk else None,
                rationale=best_rationale,
            )
        )

        if strip_unsupported and best_label == "Unsupported":
            stripped += 1
        else:
            kept_lines.append(claim)

    label_weights = {"Supported": 1.0, "Partially": 0.6, "Unsupported": 0.0}
    faithfulness = sum(label_weights[c.label] for c in verified_claims) / len(verified_claims)
    avg_conf = sum(c.confidence for c in verified_claims) / len(verified_claims)

    if all(c.label == "Supported" for c in verified_claims):
        status = "Verified"
    elif faithfulness >= 0.55:
        status = "Partially Verified"
    else:
        status = "Unverified"

    final_answer = "\n".join(kept_lines) if kept_lines else INSUFFICIENT_PHRASE
    return VerificationSummary(
        status=status,
        confidence=round(avg_conf, 3),
        faithfulness_score=round(faithfulness, 3),
        claims=verified_claims,
        verified_answer=final_answer,
        stripped_count=stripped,
    )
