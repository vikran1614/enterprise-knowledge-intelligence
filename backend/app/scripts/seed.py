"""Seed demo users and ingest the sample enterprise corpus into PostgreSQL + pgvector."""

import json
from pathlib import Path

from sqlalchemy import select

from app.config import get_settings
from app.core.logging import get_logger
from app.core.security import EXTENSION_MIME_MAP, hash_password, sha256_bytes
from app.database import SessionLocal
from app.models.document import Document, DocumentVersion, IngestionJob, IngestionStatusEnum
from app.models.user import DepartmentEnum, RoleEnum, SensitivityEnum, User
from app.scripts.generate_corpus import generate_corpus_and_benchmark
from app.services.ingestion import run_ingestion_job
from app.services.storage import save_document_file

logger = get_logger(__name__)
settings = get_settings()

DEMO_USERS = [
    ("admin@demo.com", "Alex Rivera (Admin)", RoleEnum.ADMIN, DepartmentEnum.GENERAL),
    ("manager@demo.com", "Maya Patel (Manager)", RoleEnum.MANAGER, DepartmentEnum.FINANCE),
    ("employee@demo.com", "Ethan Chen (Employee)", RoleEnum.EMPLOYEE, DepartmentEnum.ENGINEERING),
    ("guest@demo.com", "Grace Kim (Guest)", RoleEnum.GUEST, DepartmentEnum.GENERAL),
]


def seed_users(db) -> dict[str, User]:
    """Ensure all 4 demo accounts exist."""
    users: dict[str, User] = {}
    pw_hash = hash_password(settings.DEMO_SEED_PASSWORD)
    for email, name, role, dept in DEMO_USERS:
        u = db.scalar(select(User).where(User.email == email))
        if not u:
            u = User(
                email=email,
                full_name=name,
                password_hash=pw_hash,
                role=role,
                department=dept,
                is_active=True,
            )
            db.add(u)
            db.commit()
            db.refresh(u)
            logger.info("Seeded user: %s (%s)", email, role.value)
        users[role.value] = u
    return users


def seed_corpus(db, admin_user: User) -> int:
    """Generate (if missing) and index every document in /data/sample_corpus/manifest.json."""
    corpus_dir = Path(settings.SAMPLE_CORPUS_DIR)
    manifest_path = corpus_dir / "manifest.json"
    if not manifest_path.exists():
        logger.info("Generating synthetic sample corpus and benchmark...")
        generate_corpus_and_benchmark(corpus_dir, Path(settings.BENCHMARK_PATH))

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    # Index v1 before v2 so version chains are cleanly ordered
    manifest.sort(key=lambda x: (x.get("version", 1), x["filename"]))

    indexed_count = 0
    docs_by_title: dict[str, Document] = {}

    for item in manifest:
        fpath = corpus_dir / item["filename"]
        if not fpath.exists():
            logger.warning("Missing corpus file: %s", fpath)
            continue

        data = fpath.read_bytes()
        digest = sha256_bytes(data)

        existing_ver = db.scalar(select(DocumentVersion).where(DocumentVersion.sha256_hash == digest).limit(1))
        if existing_ver:
            existing_doc = db.get(Document, existing_ver.document_id)
            if existing_doc:
                docs_by_title[item["title"]] = existing_doc
            continue

        ext = fpath.suffix.lower()
        mime = EXTENSION_MIME_MAP.get(ext, "application/octet-stream")
        ver_num = int(item.get("version", 1))
        doc = docs_by_title.get(item["title"]) or db.scalar(
            select(Document).where(Document.title == item["title"]).limit(1)
        )

        if doc is None:
            doc = Document(
                title=item["title"],
                filename=item["filename"],
                file_type=ext.lstrip("."),
                owner_id=admin_user.id,
                department=DepartmentEnum(item["department"]),
                sensitivity=SensitivityEnum(item["sensitivity"]),
                allowed_roles=item["allowed_roles"],
                current_version=ver_num,
                status=IngestionStatusEnum.QUEUED,
                description=f"Sample corpus document ({item.get('category', 'general')}).",
                tags=[item.get("category", "general"), item["department"].lower()],
            )
            db.add(doc)
            db.flush()
            docs_by_title[item["title"]] = doc
        else:
            doc.current_version = max(doc.current_version, ver_num)
            doc.filename = item["filename"]
            doc.status = IngestionStatusEnum.QUEUED

        storage_path = save_document_file(doc.id, ver_num, item["filename"], data)
        ver = DocumentVersion(
            document_id=doc.id,
            version=ver_num,
            filename=item["filename"],
            storage_path=storage_path,
            sha256_hash=digest,
            file_size_bytes=len(data),
            mime_type=mime,
            uploaded_by=admin_user.id,
        )
        db.add(ver)
        db.flush()

        job = IngestionJob(
            document_id=doc.id,
            document_version_id=ver.id,
            status=IngestionStatusEnum.QUEUED,
        )
        db.add(job)
        db.commit()

        logger.info("Indexing [%s v%d] (%s / %s)...", doc.title, ver_num, item["department"], item["sensitivity"])
        result_job = run_ingestion_job(job.id, db=db)
        if result_job and result_job.status == IngestionStatusEnum.INDEXED:
            indexed_count += 1
        else:
            logger.error("Failed indexing %s: %s", item["filename"], result_job.error_message if result_job else "unknown")

    return indexed_count


def main() -> None:
    """Entrypoint for `python -m app.scripts.seed`."""
    settings.ensure_dirs()
    db = SessionLocal()
    try:
        users = seed_users(db)
        count = seed_corpus(db, users["Admin"])
        print(f"Seed complete! Demo password: {settings.DEMO_SEED_PASSWORD} | Newly indexed docs: {count}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
