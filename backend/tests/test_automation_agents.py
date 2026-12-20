"""Tests for document automation (summarize, compare, extract) and agent approval workflows."""

import uuid

from app.models.document import ChunkTypeEnum, Document, DocumentChunk, DocumentVersion, IngestionStatusEnum
from app.models.user import DepartmentEnum, RoleEnum, SensitivityEnum
from app.models.workflow import StepStatusEnum, WorkflowStatusEnum
from app.services.agent import decide_approval, start_workflow
from app.services.automation import compare_versions, extract_structured_data, summarize_document
from app.services.embeddings import get_embedding_provider
from tests.conftest import make_temp_user


def test_automation_and_agent_approval_lifecycle(db):
    admin = make_temp_user(db, RoleEnum.ADMIN, DepartmentEnum.LEGAL)
    emp = make_temp_user(db, RoleEnum.EMPLOYEE, DepartmentEnum.LEGAL)
    embedder = get_embedding_provider()

    v1_text = (
        "Parties: Acme Inc. and Orbit Corp.\n"
        "Effective Date: 2026-01-01.\n"
        "Total Value: $200,000.\n"
        "Uptime SLA: 99.9%."
    )
    v2_text = (
        "Parties: Acme Inc. and Orbit Corp.\n"
        "Effective Date: 2027-01-15.\n"
        "Total Value: $350,000.\n"
        "Uptime SLA: 99.95%.\n"
        "AI Governance Addendum: Customer data is never used for model training."
    )

    doc = Document(
        title=f"OrbitContract_{uuid.uuid4().hex[:5]}",
        filename="orbit_v2.txt",
        file_type="txt",
        owner_id=admin.id,
        department=DepartmentEnum.LEGAL,
        sensitivity=SensitivityEnum.INTERNAL,
        allowed_roles=["Admin", "Manager", "Employee"],
        current_version=2,
        status=IngestionStatusEnum.INDEXED,
    )
    db.add(doc)
    db.flush()

    ver1 = DocumentVersion(
        document_id=doc.id,
        version=1,
        filename="orbit_v1.txt",
        storage_path="/tmp/v1",
        sha256_hash=uuid.uuid4().hex * 2,
        file_size_bytes=len(v1_text),
        mime_type="text/plain",
        page_count=1,
        extracted_text=v1_text,
    )
    ver2 = DocumentVersion(
        document_id=doc.id,
        version=2,
        filename="orbit_v2.txt",
        storage_path="/tmp/v2",
        sha256_hash=uuid.uuid4().hex * 2,
        file_size_bytes=len(v2_text),
        mime_type="text/plain",
        page_count=1,
        extracted_text=v2_text,
    )
    db.add_all([ver1, ver2])
    db.flush()

    db.add(
        DocumentChunk(
            document_id=doc.id,
            document_version_id=ver2.id,
            version=2,
            chunk_index=0,
            page_number=1,
            section_heading="Contract",
            chunk_type=ChunkTypeEnum.TEXT,
            content=v2_text,
            token_count=40,
            is_latest=True,
            embedding=embedder.embed_query(v2_text),
        )
    )
    db.commit()

    try:
        # Summarize
        for mode in ("executive", "detailed", "bullet"):
            s = summarize_document(db, doc, mode=mode)
            assert s["mode"] == mode
            assert len(s["summary"]) > 10

        # Compare v1 vs v2
        diff = compare_versions(db, doc, 1, doc, 2)
        assert diff["counts"]["added"] >= 1 or diff["counts"]["changed"] >= 1

        # Structured extraction
        ext = extract_structured_data(
            db,
            doc,
            {"properties": {"parties": {"type": "string"}, "effective_date": {"type": "string"}, "total_value": {"type": "string"}}},
        )
        assert ext["extracted_data"]["effective_date"] == "2027-01-15"
        assert "$350,000" in str(ext["extracted_data"]["total_value"])
        assert "field,value,citation" in ext["csv_export"]

        # Agent workflow pauses at Pending Approval on draft_report
        wf = start_workflow(
            db,
            emp,
            title="Orbit Review",
            goal="Compare Orbit contract versions, extract effective date and amount, and draft executive report",
            document_ids=[str(doc.id)],
        )
        assert wf.status == WorkflowStatusEnum.PENDING_APPROVAL
        assert len(wf.approvals) == 1
        approval = wf.approvals[0]

        # Employee CANNOT self-approve
        try:
            decide_approval(db, emp, approval.id, decision="Approved")
            raise AssertionError("Employee must not be allowed to approve workflow steps")
        except PermissionError:
            pass

        # Admin approves -> workflow completes!
        decided = decide_approval(db, admin, approval.id, decision="Approved", comment="Verified.")
        assert decided.status == "Approved"
        db.refresh(wf)
        assert wf.status == WorkflowStatusEnum.COMPLETED
        assert all(s.status == StepStatusEnum.COMPLETED for s in wf.steps)
    finally:
        db.delete(wf)
        db.delete(doc)
        db.commit()
