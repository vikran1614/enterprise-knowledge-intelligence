"""End-to-end FastAPI API integration tests using TestClient."""

import io
import uuid


def test_health_endpoint(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"]["status"] == "ok"


def test_auth_upload_chat_audit_flow(client):
    email = f"int_{uuid.uuid4().hex[:8]}@demo.com"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": "Integration Tester", "password": "StrongPassword123!", "department": "Engineering"},
    )
    assert reg.status_code == 201, reg.text
    tokens = reg.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # Profile
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == email

    # Refresh token rotation
    ref = client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert ref.status_code == 200
    new_refresh = ref.json()["refresh_token"]

    # Old refresh token must be revoked
    old_ref = client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert old_ref.status_code == 401

    # Upload a unique TXT file
    uniq = uuid.uuid4().hex[:8]
    content = f"# Integration Spec {uniq}\n\nDeployment target is Kubernetes cluster {uniq} with 99.99% uptime."
    up = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"files": (f"int_{uniq}.txt", io.BytesIO(content.encode("utf-8")), "text/plain")},
        data={"department": "Engineering", "sensitivity": "Internal", "allowed_roles": "Admin,Manager,Employee"},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()[0]["document"]["id"]

    # Duplicate upload detection
    dup = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"files": (f"int_{uniq}_copy.txt", io.BytesIO(content.encode("utf-8")), "text/plain")},
        data={"department": "Engineering", "sensitivity": "Internal", "allowed_roles": "Admin,Manager,Employee"},
    )
    assert dup.status_code == 201
    assert dup.json()[0]["duplicate"] is True

    # Document appears in library
    listing = client.get("/api/documents", headers=headers)
    assert listing.status_code == 200
    assert any(d["id"] == doc_id for d in listing.json())

    # Chat Q&A returns answer & citations (TestClient runs BackgroundTasks synchronously before returning!)
    chat = client.post(
        "/api/chat/ask",
        headers=headers,
        json={"question": f"What is the uptime for cluster {uniq}?", "retrieval_mode": "hybrid_rerank", "verify_evidence": True},
    )
    assert chat.status_code == 200, chat.text
    chat_body = chat.json()
    assert "99.99%" in chat_body["answer"]
    assert len(chat_body["citations"]) >= 1

    # Employee forbidden from Admin user list
    forbidden = client.get("/api/admin/users", headers=headers)
    assert forbidden.status_code == 403

    # Cleanup doc & logout
    del_resp = client.delete(f"/api/documents/{doc_id}", headers=headers)
    assert del_resp.status_code == 200

    logout = client.post("/api/auth/logout", headers=headers, json={"refresh_token": new_refresh})
    assert logout.status_code == 200
