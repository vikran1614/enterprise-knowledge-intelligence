"""Shared pytest fixtures for backend unit and PostgreSQL + pgvector integration tests."""

import os
import uuid

import pytest
from fastapi.testclient import TestClient

# Default to deterministic hash embeddings during fast unit/integration tests unless overridden
os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.setdefault("RERANKER_ENABLED", "false")
os.environ.setdefault("LLM_PROVIDER", "extractive")

from app.core.security import hash_password
from app.database import SessionLocal
from app.main import app
from app.models.user import DepartmentEnum, RoleEnum, User


@pytest.fixture(scope="session")
def client() -> TestClient:
    """Return a FastAPI TestClient wired to the app."""
    return TestClient(app)


@pytest.fixture()
def db():
    """Yield a real PostgreSQL database session."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def make_temp_user(db, role: RoleEnum, department: DepartmentEnum = DepartmentEnum.ENGINEERING) -> User:
    """Create a unique test user persisted in DB."""
    email = f"test_{role.value.lower()}_{uuid.uuid4().hex[:8]}@example.com"
    u = User(
        email=email,
        full_name=f"Test {role.value}",
        password_hash=hash_password("TestPass123!"),
        role=role,
        department=department,
        is_active=True,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def auth_headers(client: TestClient, email: str, password: str = "TestPass123!") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}
