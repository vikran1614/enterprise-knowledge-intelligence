# Database Schema Reference

Database engine: **PostgreSQL 16** with extensions `vector` (`pgvector`) and `pgcrypto`.  
Managed via **SQLAlchemy 2.0** ORM and **Alembic** migrations (`backend/alembic/versions/0001_initial_schema.py`).

## Tables Overview

| Table | Purpose | Key Indexes |
| --- | --- | --- |
| `users` | Accounts, roles (`Admin`, `Manager`, `Employee`, `Guest`), departments (`HR`, `Finance`, `Legal`, `Engineering`, `General`). | Unique `ix_users_email` |
| `refresh_tokens` | SHA-256 hashed JWT refresh tokens supporting rotation & revocation. | `ix_refresh_tokens_user_id`, unique `ix_refresh_tokens_token_hash` |
| `documents` | Logical documents with RBAC policy (`department`, `sensitivity`, `allowed_roles[]`). | `GIN` on `allowed_roles`, btree on `department`, `sensitivity`, `status`, `title` |
| `document_versions` | Immutable versioned files (`v1`, `v2`, ...) with SHA-256 deduplication hash, OCR flag, extracted text. | Unique `(document_id, version)`, `ix_document_versions_sha256_hash` |
| `document_chunks` | Page- & structure-aware chunks holding dense `vector(384)` embeddings and `tsvector` lexical representation. | **HNSW** (`vector_cosine_ops`, `m=16, ef_construction=64`) on `embedding`, **GIN** on `search_vector` |
| `ingestion_jobs` | Async ingestion state machine (`Queued -> Parsing -> Embedding -> Indexed/Failed`) & retry tracking. | `ix_ingestion_jobs_document_id`, `ix_ingestion_jobs_status` |
| `conversations` | User chat sessions. | `ix_conversations_user_id` |
| `messages` | User/assistant messages with retrieval mode, model used, verification status/confidence, per-stage `latency_ms` JSONB. | `ix_messages_conversation_id` |
| `citations` | Exact link from assistant message to source `document_id`, `chunk_id`, `page_number`, snippet, score. | `ix_citations_message_id`, `ix_citations_document_id` |
| `claim_verifications` | Per-claim entailment label (`Supported`, `Partially`, `Unsupported`), confidence, rationale. | `ix_claim_verifications_message_id` |
| `agent_workflows` | Multi-step tool-calling plans & overall workflow status. | `ix_agent_workflows_user_id`, `ix_agent_workflows_status` |
| `workflow_steps` | Individual tool steps (`search_docs`, `compare`, `extract`, `summarize`, `draft_report`). | `ix_workflow_steps_workflow_id` |
| `approval_requests` | Human-in-the-loop pause gates for high-impact steps. | `ix_approval_requests_workflow_id`, `ix_approval_requests_status` |
| `audit_logs` | Immutable compliance trail: actor, query, retrieved chunk IDs, blocked count, stage latencies, injection flags. | `ix_audit_logs_user_id`, `ix_audit_logs_action`, `ix_audit_logs_created_at` |
| `evaluation_runs` | Aggregate ablation benchmark metrics (P@K, R@K, MRR, faithfulness, citations, block rate, p50/p95). | `ix_evaluation_runs_config_name` |
| `evaluation_results` | Per-query benchmark outcomes including `should_be_blocked`, `was_blocked`, `leaked`. | `ix_evaluation_results_run_id` |

## Full-Text Search Auto-Sync Trigger

A PostgreSQL trigger keeps `document_chunks.search_vector` automatically updated on every insert or update:

```sql
CREATE OR REPLACE FUNCTION update_chunk_search_vector()
RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('english', COALESCE(NEW.section_heading, '')), 'A') ||
        setweight(to_tsvector('english', COALESCE(NEW.content, '')), 'B');
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
```

## Vector Index (HNSW)

```sql
CREATE INDEX ix_document_chunks_embedding_hnsw
ON document_chunks
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);
```
