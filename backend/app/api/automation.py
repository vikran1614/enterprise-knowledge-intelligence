"""Document automation routes: summarize, compare versions, extract JSON/CSV."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.automation import CompareRequest, ExtractRequest, SummarizeRequest
from app.services.audit import record_audit_event
from app.services.automation import (
    compare_versions,
    extract_structured_data,
    get_accessible_doc_or_raise,
    summarize_document,
)

router = APIRouter(prefix="/automation", tags=["Document Automation"])


@router.post("/summarize")
def summarize(
    payload: SummarizeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Summarize an authorized document in executive, detailed, or bullet mode."""
    try:
        doc = get_accessible_doc_or_raise(db, user, payload.document_id)
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    result = summarize_document(db, doc, mode=payload.mode)
    record_audit_event(
        db,
        action="automation_summarize",
        user=user,
        resource_type="document",
        resource_id=str(doc.id),
        details={"mode": payload.mode},
    )
    return result


@router.post("/compare")
def compare(
    payload: CompareRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Compare two versions of the same document or two distinct authorized documents."""
    try:
        doc_a = get_accessible_doc_or_raise(db, user, payload.doc_a_id)
        doc_b = get_accessible_doc_or_raise(db, user, payload.doc_b_id or payload.doc_a_id)
        result = compare_versions(db, doc_a, payload.version_a, doc_b, payload.version_b)
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit_event(
        db,
        action="automation_compare",
        user=user,
        resource_type="document",
        resource_id=str(doc_a.id),
        details={"doc_b": str(doc_b.id), "counts": result["counts"]},
    )
    return result


@router.post("/extract")
def extract(
    payload: ExtractRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Extract structured JSON conforming to user-supplied JSON schema with citations and CSV export."""
    try:
        doc = get_accessible_doc_or_raise(db, user, payload.document_id)
        result = extract_structured_data(db, doc, payload.json_schema)
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit_event(
        db,
        action="automation_extract",
        user=user,
        resource_type="document",
        resource_id=str(doc.id),
        details={"fields": list(result["extracted_data"].keys())},
    )
    return result


@router.post("/extract/csv", response_class=PlainTextResponse)
def extract_csv(
    payload: ExtractRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    """Extract structured fields and download directly as CSV."""
    try:
        doc = get_accessible_doc_or_raise(db, user, payload.document_id)
        result = extract_structured_data(db, doc, payload.json_schema)
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PlainTextResponse(
        content=result["csv_export"],
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{doc.file_type}_extraction.csv"'},
    )
