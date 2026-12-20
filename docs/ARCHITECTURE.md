# System Architecture

**Enterprise Knowledge Intelligence & Document Automation System**  
*A Permission-Aware, Evidence-Verified Retrieval-Augmented Generation Architecture for Organizational Knowledge Management.*

---

## 1. The 6-Stage Pipeline

```mermaid
flowchart LR
    S1["1. Upload & Ingestion\n(SHA-256 dedup, versioning,\nmagic-byte sniffing)"]
    S2["2. Layout-Aware Parsing\n(PyMuPDF, pdfplumber,\nDOCX, PPTX, CSV, OCR)"]
    S3["3. Chunking & Indexing\n(300-500 tok, table-safe,\npgvector HNSW + GIN)"]
    S4["4. Authorized Retrieval\n(SQL RBAC WHERE filter,\nDense + BM25 RRF + Rerank)"]
    S5["5. Grounded Generation\n(XML data delimiters,\ninline [Doc, p. N] cites)"]
    S6["6. Verification & Automation\n(Claim entailment check,\ndiff, extract, agent gates)"]

    S1 --> S2 --> S3 --> S4 --> S5 --> S6
```

### Stage Breakdown
1. **Upload & Ingestion** (`app/api/documents.py`, `app/services/ingestion.py`): Validates file type via magic bytes, enforces 25 MB limit, detects SHA-256 duplicates, increments document version (`v1 -> v2`), and tracks `Queued -> Parsing -> Embedding -> Indexed / Failed` with automatic retries.
2. **Layout-Aware Parsing** (`app/services/parsing/`): Preserves page numbers, headings, slide numbers, CSV row groups, and Markdown tables (`pdfplumber`, `python-docx`, `python-pptx`, `pandas`). Falls back to **Tesseract OCR** (`pytesseract`) whenever extracted PDF page text is below threshold.
3. **Chunking & Indexing** (`app/services/chunking.py`, `app/services/embeddings.py`): Targets 400 tokens with ~50-token overlap while **never splitting a Markdown table mid-row** (headers repeat across continuation chunks). Persists 384-dim vectors in PostgreSQL 16 `pgvector` (HNSW index) and auto-maintained `tsvector` (GIN index via DB trigger).
4. **Authorized Hybrid Retrieval** (`app/services/retrieval.py`, `app/core/rbac.py`): Injects `build_document_access_filter(user)` directly into the SQL `WHERE` clause **before** vector similarity or BM25 scoring executes. Runs dense top-30 + BM25 top-30, fuses via Reciprocal Rank Fusion (`k=60`), and reranks top candidates using `cross-encoder/ms-marco-MiniLM-L-6-v2`.
5. **Grounded Generation & Citations** (`app/services/generation.py`, `app/services/llm.py`): Isolates retrieved passages inside XML `<evidence>` delimiters (prompt-injection defense) and enforces strict citation format `[Document Title, p. N]` or explicit refusal (`"I could not find this in the documents you have access to."`).
6. **Evidence Verification & Automation** (`app/services/verification.py`, `app/services/automation.py`, `app/services/agent.py`): Splits generated answers into atomic claims, verifies entailment (`Supported` / `Partially` / `Unsupported`), strips unsupported statements, and powers summarization, cross-version diff, JSON-schema extraction, and human-gated agent workflows.

---

## 2. System Deployment Architecture

```mermaid
flowchart TB
    Browser["React 18 + Vite Frontend\n(Vercel / Nginx)"]
    API["FastAPI Backend\n(Render / Docker)"]
    DB["PostgreSQL 16 + pgvector\n(Neon / Supabase / Docker)"]
    Redis["Redis 7\n(Upstash / Docker)"]
    AI["Configurable AI Providers\n(Local MiniLM / Gemini / OpenAI / Anthropic)"]
    OCR["Tesseract OCR + PyMuPDF"]

    Browser -->|"HTTPS REST + SSE\nJWT Bearer"| API
    API -->|"SQLAlchemy 2 + RBAC WHERE"| DB
    API -->|"Caching / Rate Limit"| Redis
    API --> AI
    API --> OCR
```

---

## 3. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    USERS ||--o{ REFRESH_TOKENS : owns
    USERS ||--o{ DOCUMENTS : owns
    USERS ||--o{ CONVERSATIONS : creates
    USERS ||--o{ AGENT_WORKFLOWS : launches
    USERS ||--o{ AUDIT_LOGS : triggers

    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : has
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
    DOCUMENTS ||--o{ INGESTION_JOBS : tracks
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : indexes

    CONVERSATIONS ||--o{ MESSAGES : includes
    MESSAGES ||--o{ CITATIONS : cites
    MESSAGES ||--o{ CLAIM_VERIFICATIONS : verifies

    AGENT_WORKFLOWS ||--o{ WORKFLOW_STEPS : executes
    AGENT_WORKFLOWS ||--o{ APPROVAL_REQUESTS : pauses_for
    WORKFLOW_STEPS ||--o{ APPROVAL_REQUESTS : gates

    EVALUATION_RUNS ||--o{ EVALUATION_RESULTS : records
```

---

## 4. Authorized Query Sequence Diagram

```mermaid
sequenceDiagram
    actor User
    participant UI as React Chat UI
    participant API as FastAPI /chat/stream
    participant Guard as Prompt Guard
    participant DB as PostgreSQL + pgvector
    participant Rerank as Cross-Encoder
    participant LLM as LLM Provider
    participant Ver as Entailment Verifier

    User->>UI: Ask question (mode=hybrid_rerank)
    UI->>API: POST /api/chat/stream + JWT
    API->>Guard: inspect_query(question)
    Guard-->>API: sanitized query + flags
    API->>DB: Dense HNSW + BM25 GIN WITH SQL RBAC WHERE
    DB-->>API: Authorized top-30 candidates + blocked_count
    API->>API: Reciprocal Rank Fusion (k=60)
    API->>Rerank: Score top fused pairs
    Rerank-->>API: Top-6 reranked chunks
    API->>LLM: Prompt with <evidence> XML delimiters
    LLM-->>API: Draft answer with [Doc, p. N] citations
    API->>Ver: Split claims & check entailment
    Ver-->>API: Verified answer + claim labels + confidence
    API->>DB: Persist message, citations, claims, audit_log
    API-->>UI: SSE tokens + final verification payload
    UI-->>User: Render badges + clickable page citations
```

---

## 5. Pre-Retrieval RBAC Flow

```mermaid
flowchart TD
    Q["Incoming User Query + JWT"] --> Role{"User Role?"}
    Role -->|"Admin"| All["WHERE documents.id IS NOT NULL"]
    Role -->|"Manager"| Mgr["WHERE owner = user OR\n('Manager' = ANY(allowed_roles) AND\n(sensitivity IN Public,Internal,Confidential\nOR (Restricted AND dept = user.dept)))"]
    Role -->|"Employee"| Emp["WHERE owner = user OR\n('Employee' = ANY(allowed_roles) AND\n(sensitivity IN Public,Internal\nOR (Confidential AND dept = user.dept)))"]
    Role -->|"Guest"| Gst["WHERE 'Guest' = ANY(allowed_roles)\nAND sensitivity = 'Public'"]
    All & Mgr & Emp & Gst --> Exec["Executed INSIDE SQL Query\nBEFORE vector distance or ts_rank_cd"]
    Exec --> Safe["Unauthorized rows NEVER enter memory or LLM context"]
```

---

## 6. Agent Workflow & Human Approval Flow

```mermaid
stateDiagram-v2
    [*] --> Running: User launches goal
    Running --> SearchDocs: search_docs (RBAC)
    SearchDocs --> CompareExtract: compare / extract / summarize
    CompareExtract --> PendingApproval: High-impact tool (draft_report)
    PendingApproval --> Approved: Manager/Admin Approves
    PendingApproval --> Rejected: Manager/Admin Rejects
    Approved --> Completed: Execute paused step + audit log
    Rejected --> [*]: Halted + audit log
    Completed --> [*]
```
