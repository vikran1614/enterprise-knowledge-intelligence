"""Chat Q&A API with streaming SSE responses, citations, verification, and audit logging."""

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.conversation import (
    Citation,
    ClaimVerification,
    Conversation,
    Message,
    VerificationLabelEnum,
)
from app.models.user import User
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    CitationOut,
    ClaimVerificationOut,
    ConversationSummary,
    MessageOut,
)
from app.services.audit import record_audit_event
from app.services.generation import GeneratedRAGResponse, answer_question

router = APIRouter(prefix="/chat", tags=["Chat & RAG"])


def _persist_turn(
    db: Session, user: User, payload: ChatAskRequest, rag: GeneratedRAGResponse
) -> tuple[Conversation, Message]:
    conv = None
    if payload.conversation_id:
        conv = db.get(Conversation, payload.conversation_id)
        if not conv or conv.user_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found.")
    if conv is None:
        title = payload.question.strip()[:80]
        conv = Conversation(user_id=user.id, title=title)
        db.add(conv)
        db.flush()

    db.add(Message(conversation_id=conv.id, role="user", content=payload.question))

    ver = rag.verification
    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=rag.answer,
        retrieval_mode=rag.retrieval_mode,
        model_used=rag.model_used,
        verification_status=ver.status if ver else None,
        verification_confidence=ver.confidence if ver else None,
        latency_ms=rag.stage_latencies_ms,
    )
    db.add(assistant_msg)
    db.flush()

    for cit in rag.citations:
        db.add(
            Citation(
                message_id=assistant_msg.id,
                document_id=uuid.UUID(cit["document_id"]),
                chunk_id=uuid.UUID(cit["chunk_id"]) if cit.get("chunk_id") else None,
                doc_title=cit["doc_title"],
                page_number=cit["page_number"],
                section_heading=cit.get("section_heading"),
                snippet=cit["snippet"],
                score=cit["score"],
                citation_index=cit["citation_index"],
            )
        )

    if ver:
        for cl in ver.claims:
            lbl = VerificationLabelEnum(cl.label) if cl.label in {"Supported", "Partially", "Unsupported"} else VerificationLabelEnum.PARTIALLY_SUPPORTED
            db.add(
                ClaimVerification(
                    message_id=assistant_msg.id,
                    claim_text=cl.claim_text,
                    label=lbl,
                    confidence=cl.confidence,
                    evidence_chunk_id=uuid.UUID(cl.evidence_chunk_id) if cl.evidence_chunk_id else None,
                    rationale=cl.rationale,
                )
            )

    db.commit()
    db.refresh(conv)
    db.refresh(assistant_msg)

    record_audit_event(
        db,
        action="chat_query",
        user=user,
        resource_type="conversation",
        resource_id=str(conv.id),
        query_text=payload.question,
        retrieval_mode=rag.retrieval_mode,
        model_used=rag.model_used,
        retrieved_chunk_ids=[str(c.chunk_id) for c in rag.retrieved_chunks],
        blocked_count=rag.blocked_count,
        latency_ms=rag.stage_latencies_ms.get("total_ms", 0.0),
        stage_latencies=rag.stage_latencies_ms,
        status="flagged" if rag.injection_flagged else "ok",
        details={
            "verification_status": ver.status if ver else None,
            "faithfulness": ver.faithfulness_score if ver else None,
            "guard_rules": rag.matched_guard_rules,
        },
    )
    return conv, assistant_msg


def _build_response(conv: Conversation, msg: Message, rag: GeneratedRAGResponse) -> ChatAskResponse:
    ver = rag.verification
    return ChatAskResponse(
        conversation_id=conv.id,
        message_id=msg.id,
        answer=rag.answer,
        retrieval_mode=rag.retrieval_mode,
        model_used=rag.model_used,
        verification_status=ver.status if ver else None,
        verification_confidence=ver.confidence if ver else None,
        faithfulness_score=ver.faithfulness_score if ver else None,
        stripped_unsupported_count=ver.stripped_count if ver else 0,
        blocked_chunks_count=rag.blocked_count,
        injection_flagged=rag.injection_flagged,
        citations=[CitationOut(**c) for c in rag.citations],
        claims=[
            ClaimVerificationOut(
                claim_text=c.claim_text,
                label=c.label,
                confidence=c.confidence,
                evidence_chunk_id=c.evidence_chunk_id,
                doc_title=c.doc_title,
                page_number=c.page_number,
                rationale=c.rationale,
            )
            for c in (ver.claims if ver else [])
        ],
        latency_ms=rag.stage_latencies_ms,
    )


@router.post("/ask", response_model=ChatAskResponse)
def ask_question(
    payload: ChatAskRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatAskResponse:
    """Execute permission-aware, evidence-verified RAG query."""
    rag = answer_question(
        db,
        payload.question,
        user,
        retrieval_mode=payload.retrieval_mode,
        top_k=payload.top_k,
        enforce_rbac=True,
        verify_evidence=payload.verify_evidence,
        doc_ids=payload.document_ids,
    )
    conv, msg = _persist_turn(db, user, payload, rag)
    return _build_response(conv, msg, rag)


@router.post("/stream")
async def stream_question(
    payload: ChatAskRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream grounded RAG answer tokens followed by citations and verification via SSE."""
    rag = answer_question(
        db,
        payload.question,
        user,
        retrieval_mode=payload.retrieval_mode,
        top_k=payload.top_k,
        enforce_rbac=True,
        verify_evidence=payload.verify_evidence,
        doc_ids=payload.document_ids,
    )
    conv, msg = _persist_turn(db, user, payload, rag)
    final_payload = _build_response(conv, msg, rag).model_dump(mode="json")

    async def event_gen():
        words = rag.answer.split(" ")
        for idx, word in enumerate(words):
            chunk = word + (" " if idx < len(words) - 1 else "")
            yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
            await asyncio.sleep(0.012)
        yield f"event: final\ndata: {json.dumps(final_payload)}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummary]:
    """List authenticated user's conversations."""
    convs = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return [ConversationSummary.model_validate(c) for c in convs]


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def get_conversation_messages(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MessageOut]:
    """Retrieve messages, citations, and claim verification records for a conversation."""
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    out: list[MessageOut] = []
    for m in conv.messages:
        out.append(
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                retrieval_mode=m.retrieval_mode,
                model_used=m.model_used,
                verification_status=m.verification_status,
                verification_confidence=m.verification_confidence,
                latency_ms=m.latency_ms or {},
                created_at=m.created_at,
                citations=[
                    CitationOut(
                        citation_index=c.citation_index,
                        document_id=str(c.document_id),
                        chunk_id=str(c.chunk_id) if c.chunk_id else None,
                        doc_title=c.doc_title,
                        page_number=c.page_number,
                        section_heading=c.section_heading,
                        snippet=c.snippet,
                        score=c.score,
                    )
                    for c in sorted(m.citations, key=lambda x: x.citation_index)
                ],
                claims=[
                    ClaimVerificationOut(
                        claim_text=v.claim_text,
                        label=v.label.value if hasattr(v.label, "value") else str(v.label),
                        confidence=v.confidence,
                        evidence_chunk_id=str(v.evidence_chunk_id) if v.evidence_chunk_id else None,
                        rationale=v.rationale or "",
                    )
                    for v in m.verifications
                ],
            )
        )
    return out


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Delete one of the caller's conversations."""
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    db.delete(conv)
    db.commit()
    return {"status": "deleted", "id": str(conversation_id)}
