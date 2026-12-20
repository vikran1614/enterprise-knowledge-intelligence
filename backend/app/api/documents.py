"""Document upload, versioning, RBAC-filtered library, and citation page viewer routes."""

import io
import uuid
from pathlib import Path

import fitz  # PyMuPDF
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.rbac import build_document_access_filter, can_user_access_document, can_user_upload, role_value
from app.core.security import sha256_bytes, sniff_and_validate_file
from app.database import get_db
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentVersion,
    IngestionJob,
    IngestionStatusEnum,
)
from app.models.user import DepartmentEnum, RoleEnum, SensitivityEnum, User
from app.schemas.document import (
    ChunkResponse,
    DocumentResponse,
    DocumentVersionResponse,
    IngestionJobResponse,
    UploadResponse,
)
from app.services.audit import record_audit_event
from app.services.ingestion import run_ingestion_job
from app.services.storage import delete_document_storage, save_document_file

router = APIRouter(prefix="/documents", tags=["Documents"])


def _serialize_doc(db: Session, doc: Document) -> DocumentResponse:
    chunk_count = (
        db.scalar(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc.id, DocumentChunk.is_latest.is_(True)
            )
        )
        or 0
    )
    latest_ver = db.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == doc.id, DocumentVersion.version == doc.current_version)
        .limit(1)
    )
    return DocumentResponse(
        id=doc.id,
        title=doc.title,
        filename=doc.filename,
        file_type=doc.file_type,
        owner_id=doc.owner_id,
        department=doc.department,
        sensitivity=doc.sensitivity,
        allowed_roles=list(doc.allowed_roles or []),
        current_version=doc.current_version,
        status=doc.status,
        description=doc.description,
        tags=list(doc.tags or []),
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        chunk_count=int(chunk_count),
        page_count=latest_ver.page_count if latest_ver else 0,
        ocr_used=latest_ver.ocr_used if latest_ver else False,
    )


@router.post("/upload", response_model=list[UploadResponse], status_code=status.HTTP_201_CREATED)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    department: DepartmentEnum = Form(default=DepartmentEnum.GENERAL),
    sensitivity: SensitivityEnum = Form(default=SensitivityEnum.INTERNAL),
    allowed_roles: str = Form(default="Admin,Manager,Employee"),
    title: str | None = Form(default=None),
    description: str | None = Form(default=None),
    document_id: uuid.UUID | None = Form(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[UploadResponse]:
    """Upload one or more business documents with magic-byte validation, dedup, and versioning."""
    if not can_user_upload(user):
        raise HTTPException(status_code=403, detail="Guests are not permitted to upload documents.")

    valid_role_names = {r.value for r in RoleEnum}
    parsed_roles = sorted(
        ({r.strip() for r in allowed_roles.split(",") if r.strip() in valid_role_names} | {RoleEnum.ADMIN.value})
    )
    if sensitivity == SensitivityEnum.PUBLIC and "Guest" not in parsed_roles:
        parsed_roles = sorted(set(parsed_roles) | {"Guest"})

    responses: list[UploadResponse] = []
    for upload in files:
        filename = upload.filename or "uploaded_file"
        data = await upload.read()
        try:
            ext, mime_type = sniff_and_validate_file(filename, data)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"{filename}: {exc}") from exc

        digest = sha256_bytes(data)

        # Explicit new version upload to existing document
        target_doc: Document | None = None
        if document_id is not None:
            target_doc = db.get(Document, document_id)
            if not target_doc or not can_user_access_document(user, target_doc):
                raise HTTPException(status_code=404, detail="Target document not found or access denied.")
        else:
            # Check exact SHA-256 duplicate among existing versions
            existing_ver = db.scalar(
                select(DocumentVersion)
                .join(Document, DocumentVersion.document_id == Document.id)
                .where(DocumentVersion.sha256_hash == digest)
                .limit(1)
            )
            if existing_ver:
                existing_doc = db.get(Document, existing_ver.document_id)
                if existing_doc:
                    responses.append(
                        UploadResponse(
                            document=_serialize_doc(db, existing_doc),
                            version=existing_ver.version,
                            duplicate=True,
                            is_new_version=False,
                            message=f"Duplicate file detected (matches '{existing_doc.title}' v{existing_ver.version}).",
                        )
                    )
                    continue

            # Auto-version if same filename already uploaded in same department
            target_doc = db.scalar(
                select(Document).where(
                    Document.filename == filename,
                    Document.department == department,
                )
            )

        is_new_version = target_doc is not None
        if target_doc is None:
            doc_title = (title.strip() if title and len(files) == 1 else Path(filename).stem.replace("_", " ").replace("-", " ").title())
            target_doc = Document(
                title=doc_title,
                filename=filename,
                file_type=ext.lstrip("."),
                owner_id=user.id,
                department=department,
                sensitivity=sensitivity,
                allowed_roles=parsed_roles,
                current_version=1,
                status=IngestionStatusEnum.QUEUED,
                description=description,
                tags=[],
            )
            db.add(target_doc)
            db.flush()
            new_version_num = 1
        else:
            if not can_user_access_document(user, target_doc):
                raise HTTPException(status_code=403, detail="Not permitted to create a new version of this document.")
            new_version_num = target_doc.current_version + 1
            target_doc.current_version = new_version_num
            target_doc.filename = filename
            target_doc.file_type = ext.lstrip(".")
            target_doc.status = IngestionStatusEnum.QUEUED

        storage_path = save_document_file(target_doc.id, new_version_num, filename, data)
        ver = DocumentVersion(
            document_id=target_doc.id,
            version=new_version_num,
            filename=filename,
            storage_path=storage_path,
            sha256_hash=digest,
            file_size_bytes=len(data),
            mime_type=mime_type,
            uploaded_by=user.id,
        )
        db.add(ver)
        db.flush()

        job = IngestionJob(
            document_id=target_doc.id,
            document_version_id=ver.id,
            status=IngestionStatusEnum.QUEUED,
        )
        db.add(job)
        db.commit()
        db.refresh(target_doc)
        db.refresh(job)

        record_audit_event(
            db,
            action="document_upload_version" if is_new_version else "document_upload",
            user=user,
            resource_type="document",
            resource_id=str(target_doc.id),
            details={
                "filename": filename,
                "version": new_version_num,
                "sha256": digest[:16],
                "size_bytes": len(data),
                "department": department.value,
                "sensitivity": sensitivity.value,
                "allowed_roles": parsed_roles,
            },
        )

        # Dispatch background parsing + chunking + embedding job
        background_tasks.add_task(run_ingestion_job, job.id)

        responses.append(
            UploadResponse(
                document=_serialize_doc(db, target_doc),
                version=new_version_num,
                duplicate=False,
                is_new_version=is_new_version,
                job_id=job.id,
                message=(
                    f"Uploaded version v{new_version_num} of '{target_doc.title}'. Indexing queued."
                    if is_new_version
                    else f"Uploaded '{target_doc.title}'. Indexing queued."
                ),
            )
        )

    return responses


@router.get("", response_model=list[DocumentResponse])
def list_documents(
    department: DepartmentEnum | None = Query(default=None),
    sensitivity: SensitivityEnum | None = Query(default=None),
    doc_status: IngestionStatusEnum | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentResponse]:
    """List documents strictly filtered by the caller's RBAC permissions."""
    stmt = (
        select(Document)
        .where(build_document_access_filter(user))
        .order_by(Document.updated_at.desc())
    )
    if department:
        stmt = stmt.where(Document.department == department)
    if sensitivity:
        stmt = stmt.where(Document.sensitivity == sensitivity)
    if doc_status:
        stmt = stmt.where(Document.status == doc_status)
    if search:
        like_pat = f"%{search.strip()}%"
        stmt = stmt.where((Document.title.ilike(like_pat)) | (Document.filename.ilike(like_pat)))
    docs = db.scalars(stmt).all()
    return [_serialize_doc(db, d) for d in docs]


@router.get("/jobs", response_model=list[IngestionJobResponse])
def list_ingestion_jobs(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[IngestionJobResponse]:
    """List recent ingestion jobs visible to the user."""
    stmt = (
        select(IngestionJob)
        .join(Document, IngestionJob.document_id == Document.id)
        .where(build_document_access_filter(user))
        .order_by(IngestionJob.created_at.desc())
        .limit(50)
    )
    jobs = db.scalars(stmt).all()
    return [IngestionJobResponse.model_validate(j) for j in jobs]


@router.get("/{doc_id}", response_model=DocumentResponse)
def get_document(
    doc_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Fetch a single document's metadata (RBAC-checked)."""
    doc = db.get(Document, doc_id)
    if not doc or not can_user_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found or access denied.")
    return _serialize_doc(db, doc)


@router.get("/{doc_id}/versions", response_model=list[DocumentVersionResponse])
def list_document_versions(
    doc_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentVersionResponse]:
    """List all immutable versions of a document (RBAC-checked)."""
    doc = db.get(Document, doc_id)
    if not doc or not can_user_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found or access denied.")
    vers = db.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.version.desc())
    ).all()
    return [DocumentVersionResponse.model_validate(v) for v in vers]


@router.get("/{doc_id}/chunks", response_model=list[ChunkResponse])
def list_document_chunks(
    doc_id: uuid.UUID,
    page: int | None = Query(default=None),
    version: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ChunkResponse]:
    """Return indexed chunks for a document (RBAC-checked)."""
    doc = db.get(Document, doc_id)
    if not doc or not can_user_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found or access denied.")
    stmt = select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
    if version is not None:
        stmt = stmt.where(DocumentChunk.version == version)
    else:
        stmt = stmt.where(DocumentChunk.is_latest.is_(True))
    if page is not None:
        stmt = stmt.where(DocumentChunk.page_number == page)
    stmt = stmt.order_by(DocumentChunk.page_number.asc(), DocumentChunk.chunk_index.asc())
    return [ChunkResponse.model_validate(c) for c in db.scalars(stmt).all()]


@router.get("/{doc_id}/file")
def download_document_file(
    doc_id: uuid.UUID,
    version: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Serve the original uploaded document inline for viewing/download (RBAC-checked)."""
    doc = db.get(Document, doc_id)
    if not doc or not can_user_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found or access denied.")
    target_ver = version or doc.current_version
    ver = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.document_id == doc.id, DocumentVersion.version == target_ver
        )
    )
    if not ver or not Path(ver.storage_path).exists():
        raise HTTPException(status_code=404, detail="Document file version not found.")
    return FileResponse(
        path=ver.storage_path,
        media_type=ver.mime_type,
        filename=ver.filename,
        headers={"Content-Disposition": f'inline; filename="{ver.filename}"'},
    )


@router.get("/{doc_id}/pages/{page_number}")
def get_document_page(
    doc_id: uuid.UUID,
    page_number: int,
    version: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return structured text/table chunks for a specific page (supports citation viewer)."""
    doc = db.get(Document, doc_id)
    if not doc or not can_user_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found or access denied.")
    target_ver = version or doc.current_version
    ver = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.document_id == doc.id, DocumentVersion.version == target_ver
        )
    )
    chunks = db.scalars(
        select(DocumentChunk)
        .where(
            DocumentChunk.document_id == doc.id,
            DocumentChunk.version == target_ver,
            DocumentChunk.page_number == page_number,
        )
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()
    return {
        "document_id": str(doc.id),
        "title": doc.title,
        "filename": doc.filename,
        "file_type": doc.file_type,
        "version": target_ver,
        "page_number": page_number,
        "page_count": ver.page_count if ver else 1,
        "has_pdf_preview": doc.file_type == "pdf",
        "chunks": [
            {
                "id": str(c.id),
                "section_heading": c.section_heading,
                "chunk_type": c.chunk_type.value if hasattr(c.chunk_type, "value") else c.chunk_type,
                "content": c.content,
            }
            for c in chunks
        ],
    }


@router.get("/{doc_id}/pages/{page_number}/image")
def render_pdf_page_image(
    doc_id: uuid.UUID,
    page_number: int,
    highlight: str | None = Query(default=None),
    version: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Render a PDF page to PNG with optional yellow highlight over the cited passage."""
    doc = db.get(Document, doc_id)
    if not doc or not can_user_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found or access denied.")
    if doc.file_type != "pdf":
        raise HTTPException(status_code=400, detail="Page image rendering is only available for PDF files.")
    target_ver = version or doc.current_version
    ver = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.document_id == doc.id, DocumentVersion.version == target_ver
        )
    )
    if not ver or not Path(ver.storage_path).exists():
        raise HTTPException(status_code=404, detail="PDF file not found.")

    pdf = fitz.open(ver.storage_path)
    try:
        idx = max(0, min(page_number - 1, len(pdf) - 1))
        page = pdf[idx]
        if highlight:
            phrase = highlight.strip()[:220]
            rects = page.search_for(phrase)
            if not rects:
                # Fall back to first distinct sentence/fragment
                short = " ".join(phrase.split()[:8])
                if len(short) >= 8:
                    rects = page.search_for(short)
            for rect in rects[:8]:
                annot = page.add_highlight_annot(rect)
                annot.set_colors(stroke=(1.0, 0.92, 0.23))
                annot.update()
        pix = page.get_pixmap(dpi=150)
        buf = io.BytesIO(pix.tobytes("png"))
        return Response(content=buf.getvalue(), media_type="image/png")
    finally:
        pdf.close()


@router.post("/{doc_id}/reindex", response_model=IngestionJobResponse)
def reindex_document(
    doc_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IngestionJobResponse:
    """Trigger re-indexing of a document's latest version (owner or Admin/Manager)."""
    doc = db.get(Document, doc_id)
    if not doc or not can_user_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found or access denied.")
    if role_value(user) not in {RoleEnum.ADMIN.value, RoleEnum.MANAGER.value} and doc.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Insufficient permissions to reindex this document.")
    ver = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.document_id == doc.id, DocumentVersion.version == doc.current_version
        )
    )
    if not ver:
        raise HTTPException(status_code=404, detail="Latest version not found.")
    job = IngestionJob(
        document_id=doc.id,
        document_version_id=ver.id,
        status=IngestionStatusEnum.QUEUED,
    )
    doc.status = IngestionStatusEnum.QUEUED
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(run_ingestion_job, job.id)
    return IngestionJobResponse.model_validate(job)


@router.delete("/{doc_id}", status_code=status.HTTP_200_OK)
def delete_document(
    doc_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Delete a document and all versions/chunks (Admin or document owner)."""
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if role_value(user) != RoleEnum.ADMIN.value and doc.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only Admins or the document owner can delete this document.")
    title = doc.title
    db.delete(doc)
    db.commit()
    delete_document_storage(doc_id)
    record_audit_event(
        db,
        action="document_delete",
        user=user,
        resource_type="document",
        resource_id=str(doc_id),
        details={"title": title},
    )
    return {"status": "deleted", "id": str(doc_id)}
