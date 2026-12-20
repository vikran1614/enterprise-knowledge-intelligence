# API Documentation

Base URL: `http://localhost:8000/api`  
Interactive Swagger UI: `http://localhost:8000/docs`  
Exported OpenAPI JSON: [`docs/openapi.json`](./openapi.json)

Authentication: Bearer JWT access token in `Authorization: Bearer <token>` header.

---

## Health

### `GET /api/health`
Returns API, PostgreSQL, and `pgvector` extension health status.
```json
{
  "status": "ok",
  "service": "Enterprise Knowledge Intelligence",
  "version": "1.0.0",
  "database": { "status": "ok", "pgvector_version": "0.8.0" },
  "embedding_provider": "local",
  "llm_provider": "extractive",
  "reranker_enabled": true
}
```

---

## Authentication (`/api/auth`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/auth/register` | Public | Register a new `Employee` account. Returns JWT access + refresh pair. |
| `POST` | `/auth/login` | Public | Authenticate email + password. Returns JWT access + refresh pair. |
| `POST` | `/auth/refresh` | Public | Rotate valid refresh token for new access + refresh tokens. |
| `POST` | `/auth/logout` | Bearer | Revoke refresh token and log audit event. |
| `GET` | `/auth/me` | Bearer | Return authenticated user profile (`role`, `department`). |

Example `POST /api/auth/login`:
```json
// Request
{ "email": "admin@demo.com", "password": "DemoPass123!" }

// Response (200)
{
  "access_token": "eyJ...",
  "refresh_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 3600,
  "user": { "id": "...", "email": "admin@demo.com", "full_name": "Alex Rivera (Admin)", "role": "Admin", "department": "General", "is_active": true }
}
```

---

## Documents (`/api/documents`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/documents/upload` | Employee+ | Multipart upload (max 25 MB, magic-byte sniffing, SHA-256 dedup, versioning). |
| `GET` | `/documents` | Bearer | List authorized documents filtered by `department`, `sensitivity`, `status`, `search`. |
| `GET` | `/documents/jobs` | Bearer | List background ingestion job statuses. |
| `GET` | `/documents/{doc_id}` | Bearer (RBAC) | Get document metadata. |
| `GET` | `/documents/{doc_id}/versions` | Bearer (RBAC) | List immutable file versions (`v1`, `v2`, ...). |
| `GET` | `/documents/{doc_id}/chunks` | Bearer (RBAC) | Inspect page-aware chunks (`?page=&version=`). |
| `GET` | `/documents/{doc_id}/file` | Bearer (RBAC) | Stream original file inline or download. |
| `GET` | `/documents/{doc_id}/pages/{page_number}` | Bearer (RBAC) | Structured page chunks for citation viewer. |
| `GET` | `/documents/{doc_id}/pages/{page_number}/image` | Bearer (RBAC) | PyMuPDF rendered PNG page with optional `?highlight=...` annotation. |
| `POST` | `/documents/{doc_id}/reindex` | Owner/Mgr/Admin | Queue re-indexing of latest version. |
| `DELETE` | `/documents/{doc_id}` | Owner/Admin | Delete document, versions, chunks, and stored files. |

---

## Chat & RAG (`/api/chat`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/chat/ask` | Bearer | Full grounded RAG Q&A with RBAC, citations, verification, and audit logging. |
| `POST` | `/chat/stream` | Bearer | Server-Sent Events (`event: token`, `event: final`) streaming RAG response. |
| `GET` | `/chat/conversations` | Bearer | List user's conversations. |
| `GET` | `/chat/conversations/{id}/messages` | Bearer | Retrieve conversation messages, citations, and claim verifications. |
| `DELETE` | `/chat/conversations/{id}` | Bearer | Delete a conversation. |

Example `POST /api/chat/ask`:
```json
// Request
{
  "question": "How many days of paid annual leave do employees accrue?",
  "retrieval_mode": "hybrid_rerank",
  "top_k": 6,
  "verify_evidence": true
}

// Response (200)
{
  "conversation_id": "...",
  "message_id": "...",
  "answer": "Full-time employees accrue 24 days of paid annual leave per calendar year effective January 2027. [Employee Handbook, p. 1]",
  "retrieval_mode": "hybrid_rerank",
  "model_used": "local-extractive-synthesizer",
  "verification_status": "Verified",
  "verification_confidence": 0.94,
  "faithfulness_score": 1.0,
  "stripped_unsupported_count": 0,
  "blocked_chunks_count": 0,
  "injection_flagged": false,
  "citations": [{ "citation_index": 1, "document_id": "...", "doc_title": "Employee Handbook", "page_number": 1, "snippet": "...", "score": 0.89 }],
  "claims": [{ "claim_text": "...", "label": "Supported", "confidence": 0.94, "rationale": "..." }],
  "latency_ms": { "total_ms": 142.3 }
}
```

---

## Document Automation (`/api/automation`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/automation/summarize` | Bearer (RBAC) | Summarize document (`executive`, `detailed`, `bullet`) with citations. |
| `POST` | `/automation/compare` | Bearer (RBAC) | Diff `v1` vs `v2` (or two documents) returning `added`, `removed`, `changed` clauses. |
| `POST` | `/automation/extract` | Bearer (RBAC) | Extract structured JSON matching user JSON Schema + citations + CSV string. |
| `POST` | `/automation/extract/csv` | Bearer (RBAC) | Download extracted structured fields directly as `text/csv`. |

---

## Agent Workflows & Human Approvals (`/api/workflows`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/workflows` | Bearer | Launch multi-step tool-calling agent workflow; pauses on high-impact steps. |
| `GET` | `/workflows` | Bearer | List workflows (Admins/Managers see all; others see own). |
| `GET` | `/workflows/{id}` | Bearer | Inspect workflow plan, steps, outputs, and approvals. |
| `GET` | `/workflows/approvals/inbox` | Manager/Admin | List `Pending` human approval requests. |
| `POST` | `/workflows/approvals/{id}/decide` | Manager/Admin | Approve (resumes execution) or Reject paused high-impact step. |

---

## Audit, Admin & Evaluation

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/audit/logs` | Manager/Admin | Filterable audit trail (`action`, `user_id`, `status`, `limit`, `offset`). |
| `GET` | `/audit/summary` | Manager/Admin | Aggregated KPIs, events by action/role, blocked chunks, latency. |
| `GET` | `/admin/users` | Admin | List all users. |
| `PATCH` | `/admin/users/{id}` | Admin | Update user role, department, or active flag. |
| `PATCH` | `/admin/documents/{id}/permissions` | Admin | Update document department, sensitivity, and `allowed_roles`. |
| `GET` | `/evaluation/runs` | Bearer | List saved ablation evaluation runs. |
| `GET` | `/evaluation/runs/{id}/results` | Bearer | Per-query benchmark outcomes for a run. |
| `GET` | `/evaluation/latest-summary` | Public | Latest JSON ablation report + leak tests + stress tests. |
| `GET` | `/evaluation/export/csv` | Public | Download ablation summary as CSV. |
| `GET` | `/evaluation/charts/{name}` | Public | Serve generated PNG charts (`retrieval_comparison.png`, etc.). |
| `POST` | `/evaluation/trigger` | Admin | Trigger full benchmark run in background. |
