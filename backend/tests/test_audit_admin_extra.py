"""Additional integration tests for audit analytics, admin permissions, and citation page viewer."""

import io
import uuid

from app.models.user import DepartmentEnum, RoleEnum
from app.services.audit import get_audit_summary, list_audit_logs
from app.services.embeddings import HashEmbeddingProvider
from app.services.reranker import LexicalRerankerFallback
from tests.conftest import auth_headers, make_temp_user


def test_audit_summary_and_admin_endpoints(client, db):
    admin = make_temp_user(db, RoleEnum.ADMIN, DepartmentEnum.GENERAL)
    emp = make_temp_user(db, RoleEnum.EMPLOYEE, DepartmentEnum.ENGINEERING)
    admin_hdr = auth_headers(client, admin.email)
    emp_hdr = auth_headers(client, emp.email)

    # Admin can view users & update employee department
    users = client.get("/api/admin/users", headers=admin_hdr)
    assert users.status_code == 200
    assert any(u["email"] == emp.email for u in users.json())

    upd = client.patch(
        f"/api/admin/users/{emp.id}",
        headers=admin_hdr,
        json={"department": "Finance"},
    )
    assert upd.status_code == 200
    assert upd.json()["department"] == "Finance"

    # Admin cannot deactivate self
    self_deact = client.patch(f"/api/admin/users/{admin.id}", headers=admin_hdr, json={"is_active": False})
    assert self_deact.status_code == 400

    # Audit endpoints
    summary = client.get("/api/audit/summary?days=7", headers=admin_hdr)
    assert summary.status_code == 200
    assert "total_events" in summary.json()

    logs = client.get("/api/audit/logs?limit=10", headers=admin_hdr)
    assert logs.status_code == 200
    assert isinstance(logs.json(), list)

    # Direct service helpers
    svc_sum = get_audit_summary(db, days=7)
    assert svc_sum["window_days"] == 7
    assert isinstance(list_audit_logs(db, limit=5, action="user_login"), list)

    # Upload doc & update permissions as admin, inspect page/chunks/file
    uniq = uuid.uuid4().hex[:6]
    up = client.post(
        "/api/documents/upload",
        headers=admin_hdr,
        files={"files": (f"perm_{uniq}.txt", io.BytesIO(f"# Policy {uniq}\n\nSecret guideline text for testing.".encode()), "text/plain")},
        data={"department": "HR", "sensitivity": "Internal", "allowed_roles": "Admin,Manager,Employee"},
    )
    assert up.status_code == 201
    doc_id = up.json()[0]["document"]["id"]

    perm = client.patch(
        f"/api/admin/documents/{doc_id}/permissions",
        headers=admin_hdr,
        json={"sensitivity": "Restricted", "allowed_roles": ["Admin"]},
    )
    assert perm.status_code == 200
    assert perm.json()["sensitivity"] == "Restricted"

    # Employee is now blocked from viewing that document!
    blocked = client.get(f"/api/documents/{doc_id}", headers=emp_hdr)
    assert blocked.status_code == 404

    # Admin can inspect page, chunks, versions, and raw file
    assert client.get(f"/api/documents/{doc_id}/pages/1", headers=admin_hdr).status_code == 200
    assert client.get(f"/api/documents/{doc_id}/chunks", headers=admin_hdr).status_code == 200
    assert client.get(f"/api/documents/{doc_id}/versions", headers=admin_hdr).status_code == 200
    assert client.get(f"/api/documents/{doc_id}/file", headers=admin_hdr).status_code == 200
    assert client.delete(f"/api/documents/{doc_id}", headers=admin_hdr).status_code == 200


def test_hash_embedder_and_lexical_reranker_helpers():
    emb = HashEmbeddingProvider(dim=384)
    v = emb.embed_query("enterprise rag security")
    assert len(v) == 384
    assert emb.embed_texts([""])[0] == [0.0] * 384

    rr = LexicalRerankerFallback()
    scores = rr.score_pairs("annual leave policy", ["annual leave policy gives 24 days", "unrelated weather report"])
    assert scores[0] > scores[1]
    assert rr.score_pairs("", ["a"]) == [0.0]
