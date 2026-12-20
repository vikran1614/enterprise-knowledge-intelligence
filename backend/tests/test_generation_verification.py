"""Tests for grounded generation, inline citations, and claim-to-citation entailment verification."""

import uuid

from app.services.llm import ExtractiveGroundedLLM
from app.services.retrieval import RetrievedChunk
from app.services.verification import INSUFFICIENT_PHRASE, split_claims, verify_answer


def _chunk(title: str, page: int, content: str) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        doc_title=title,
        filename=f"{title}.pdf",
        department="HR",
        sensitivity="Internal",
        version=1,
        page_number=page,
        section_heading="Policy",
        chunk_type="text",
        content=content,
        final_score=0.92,
    )


def test_extractive_llm_generates_cited_answer():
    llm = ExtractiveGroundedLLM()
    prompt = (
        '<evidence id="1" document="Employee Handbook" page="1" section="Leave">\n'
        "Full-time employees accrue 24 days of paid annual leave per calendar year. "
        "Unused leave up to 8 days may carry over to the following year.\n"
        "</evidence>\n\n"
        "Question: How many days of paid annual leave do employees accrue?"
    )
    ans = llm.generate("sys", prompt)
    assert "24 days" in ans
    assert "[Employee Handbook, p. 1]" in ans


def test_extractive_llm_refuses_without_evidence():
    llm = ExtractiveGroundedLLM()
    assert llm.generate("sys", "Question: What is the secret?") == INSUFFICIENT_PHRASE


def test_claim_splitting_and_verification_labels():
    c1 = _chunk(
        "Employee Handbook",
        1,
        "Full-time employees accrue 24 days of paid annual leave per calendar year. "
        "Unused leave up to 8 days may carry over.",
    )
    answer = (
        "Full-time employees accrue 24 days of paid annual leave per calendar year. [Employee Handbook, p. 1]\n"
        "Acme awards every employee a private helicopter on Mars after 99 years. [Employee Handbook, p. 1]"
    )
    claims = split_claims(answer)
    assert len(claims) == 2

    summary = verify_answer(answer, [c1], strip_unsupported=True, use_llm_judge=False)
    assert summary.claims[0].label == "Supported"
    assert summary.claims[1].label == "Unsupported"
    assert summary.stripped_count == 1
    assert "helicopter" not in summary.verified_answer
    assert "24 days" in summary.verified_answer


def test_numeric_mismatch_caught_by_verifier():
    c1 = _chunk("Benefits Guide", 1, "Acme pays 90% of employee medical insurance premiums.")
    bad = "Acme pays 45% of employee medical insurance premiums. [Benefits Guide, p. 1]"
    res = verify_answer(bad, [c1], strip_unsupported=False, use_llm_judge=False)
    assert res.claims[0].label in {"Partially", "Unsupported"}
    assert "Numeric mismatch" in res.claims[0].rationale
