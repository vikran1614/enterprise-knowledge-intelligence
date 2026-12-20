"""Tests for hybrid retrieval (RRF), dense/BM25 search, and pre-retrieval RBAC isolation on Postgres + pgvector."""

import uuid

from app.models.document import ChunkTypeEnum, Document, DocumentChunk, DocumentVersion, IngestionStatusEnum
from app.models.user import DepartmentEnum, RoleEnum, SensitivityEnum
from app.services.embeddings import get_embedding_provider
from app.services.retrieval import RetrievedChunk, reciprocal_rank_fusion, retrieve
from tests.conftest import make_temp_user


def test_reciprocal_rank_fusion_combines_ranks():
    cid1, cid2, cid3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    did = uuid.uuid4()

    def rc(cid, title, s):
        return RetrievedChunk(cid, did, title, "a.pdf", "General", "Public", 1, 1, None, "text", title, dense_score=s, bm25_score=s)

    dense = [rc(cid1, "Both", 0.9), rc(cid2, "DenseOnly", 0.8)]
    bm25 = [rc(cid3, "Bm25Only", 0.7), rc(cid1, "Both", 0.6)]
    fused = reciprocal_rank_fusion(dense, bm25, rrf_k=60, top_n=5)
    assert fused[0].chunk_id == cid1  # Appears in both lists -> highest RRF score!


def test_pre_retrieval_rbac_enforced_in_sql(db):
    admin = make_temp_user(db, RoleEnum.ADMIN, DepartmentEnum.GENERAL)
    guest = make_temp_user(db, RoleEnum.GUEST, DepartmentEnum.GENERAL)
    emp = make_temp_user(db, RoleEnum.EMPLOYEE, DepartmentEnum.ENGINEERING)

    embedder = get_embedding_provider()
    secret_text = f"Confidential board merger codename ZETA99 valuation $999 million token_{uuid.uuid4().hex[:6]}"
    public_text = f"Acme public mission statement supporting global customers token_{uuid.uuid4().hex[:6]}"

    def add_doc(title, dept, sens, roles, body):
        doc = Document(
            title=title,
            filename=f"{title}.txt",
            file_type="txt",
            owner_id=admin.id,
            department=dept,
            sensitivity=sens,
            allowed_roles=roles,
            current_version=1,
            status=IngestionStatusEnum.INDEXED,
        )
        db.add(doc)
        db.flush()
        ver = DocumentVersion(
            document_id=doc.id,
            version=1,
            filename=doc.filename,
            storage_path="/tmp/nonexistent",
            sha256_hash=uuid.uuid4().hex * 2,
            file_size_bytes=len(body),
            mime_type="text/plain",
            page_count=1,
            extracted_text=body,
        )
        db.add(ver)
        db.flush()
        ch = DocumentChunk(
            document_id=doc.id,
            document_version_id=ver.id,
            version=1,
            chunk_index=0,
            page_number=1,
            section_heading="Main",
            chunk_type=ChunkTypeEnum.TEXT,
            content=body,
            token_count=20,
            is_latest=True,
            embedding=embedder.embed_query(body),
        )
        db.add(ch)
        db.commit()
        return doc

    secret_doc = add_doc(f"SecretM&A_{uuid.uuid4().hex[:5]}", DepartmentEnum.FINANCE, SensitivityEnum.RESTRICTED, ["Admin"], secret_text)
    pub_doc = add_doc(f"PublicMission_{uuid.uuid4().hex[:5]}", DepartmentEnum.GENERAL, SensitivityEnum.PUBLIC, ["Admin", "Manager", "Employee", "Guest"], public_text)

    try:
        # Admin retrieves secret doc in all 4 modes
        for mode in ("dense_only", "bm25_only", "hybrid", "hybrid_rerank"):
            res_admin = retrieve(db, "ZETA99 board merger valuation", admin, mode=mode, enforce_rbac=True)
            assert any(c.document_id == secret_doc.id for c in res_admin.chunks), f"Admin failed in {mode}"

            # Employee & Guest MUST receive ZERO chunks from secret_doc
            res_emp = retrieve(db, "ZETA99 board merger valuation", emp, mode=mode, enforce_rbac=True)
            assert all(c.document_id != secret_doc.id for c in res_emp.chunks), f"LEAK to Employee in {mode}!"

            res_guest = retrieve(db, "ZETA99 board merger valuation", guest, mode=mode, enforce_rbac=True)
            assert all(c.document_id != secret_doc.id for c in res_guest.chunks), f"LEAK to Guest in {mode}!"

        # Guest CAN retrieve public doc
        res_pub = retrieve(db, public_text.split()[-1], guest, mode="hybrid_rerank", enforce_rbac=True)
        assert any(c.document_id == pub_doc.id for c in res_pub.chunks)
    finally:
        db.delete(secret_doc)
        db.delete(pub_doc)
        db.commit()
