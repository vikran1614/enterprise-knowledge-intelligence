# Enterprise Knowledge Intelligence & Document Automation System

**A Permission-Aware, Evidence-Verified Retrieval-Augmented Generation Architecture for Organizational Knowledge Management.**

[![CI Pipeline](https://github.com/vikran1614/enterprise-knowledge-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/vikran1614/enterprise-knowledge-intelligence/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **Live Links:** Deployment configs (`render.yaml`, `vercel.json`, `docker-compose.yml`) are ready — see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for live cloud URLs once connected.  
> **Local Start:** `http://localhost:3000` (UI) · `http://localhost:8000/docs` (Swagger API)

---

## Research Question

> *Does a permission-aware, evidence-verified hybrid RAG pipeline improve citation correctness and eliminate unauthorized information exposure compared with a dense-only RAG baseline, and what are the trade-offs in answer completeness and latency?*

---

## Architecture Overview

```mermaid
flowchart LR
    U["Upload\n(PDF/DOCX/PPTX/CSV/TXT)"] --> P["Layout-Aware Parsing\n(+ Tables & Tesseract OCR)"]
    P --> C["Structure-Aware Chunking\n(pgvector HNSW + tsvector GIN)"]
    C --> R["Authorized Hybrid Retrieval\n(SQL RBAC WHERE + RRF + Rerank)"]
    R --> G["Grounded Generation\n(XML Evidence + [Doc, p. N])"]
    G --> V["Claim Verification &\nHuman-Gated Agents"]
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for full system, ER, query sequence, RBAC flow, and agent approval diagrams.

---

## Key Features

- **Pre-Retrieval RBAC Security:** 4 roles (`Admin`, `Manager`, `Employee`, `Guest`), 5 departments (`HR`, `Finance`, `Legal`, `Engineering`, `General`), 4 sensitivities (`Public`, `Internal`, `Confidential`, `Restricted`). Authorization executes **inside the SQL `WHERE` clause** before pgvector distance or BM25 scoring.
- **Layout-Aware Multi-Format Parsing:** PyMuPDF + `pdfplumber` tables + **Tesseract OCR fallback** for scanned PDFs, `python-docx`, `python-pptx` (with speaker notes), `pandas` CSV row groups, and heading-aware TXT/MD.
- **Table-Safe Structure-Aware Chunking:** Targets 400 tokens (~50 overlap) and **never splits a Markdown table mid-row** (headers repeat across continuation chunks).
- **Hybrid Retrieval + Reranking:** Dense top-30 (`pgvector` HNSW, `all-MiniLM-L6-v2` 384-dim) + BM25 top-30 (`tsvector` GIN) + Reciprocal Rank Fusion (`k=60`) + `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker.
- **Grounded Generation & Inline Citations:** Strict refusal when evidence is insufficient; `<evidence>` XML delimiters isolate untrusted text; clicking `[Document Title, p. N]` opens the page viewer with yellow passage highlighting.
- **Evidence Verification:** Claim-by-claim entailment check labeling each claim `Supported`, `Partially`, or `Unsupported`, stripping unsupported statements, and displaying a confidence badge.
- **Document Automation:** Summarization (`executive`, `detailed`, `bullet`), cross-version diff (`v1` vs `v2`), JSON-schema structured extraction + CSV export.
- **Multi-Step AI Agents with Human Approval Gates:** Tools (`search_docs`, `summarize`, `compare`, `extract`, `draft_report`) pause automatically at **`Pending Approval`** for Manager/Admin sign-off.
- **Evaluation Suite:** 30 multi-format enterprise docs (+ 3 `v2` versions), 110 labeled queries (including prompt-injection attacks), 5-config ablation runner, parsing stress tests, CSV/JSON exports, and charts.
- **Full Observability:** Immutable audit trail recording actor, query, retrieved chunks, blocked counts, injection flags, and per-stage latency.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| Backend | Python 3.11, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2 |
| Database & Search | PostgreSQL 16 + `pgvector` (HNSW), `tsvector` FTS (GIN), Redis 7 |
| Parsing & OCR | PyMuPDF (`fitz`), `pdfplumber`, `python-docx`, `python-pptx`, `pandas`, Tesseract OCR |
| AI / Retrieval | `sentence-transformers` (`all-MiniLM-L6-v2`, `ms-marco-MiniLM-L-6-v2`), pluggable Gemini / OpenAI / Anthropic + zero-key local grounded fallback |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, React Router, Recharts |
| Auth & Security | JWT (access + refresh rotation), bcrypt, magic-byte file sniffing, prompt-injection guard |
| DevOps & Testing | Docker Compose, GitHub Actions CI, Render, Vercel, pytest, Vitest, Playwright |

---

## Quick Start (One Command)

```bash
cp .env.example .env
docker compose up -d --build

# Seed demo users & index 30-document multi-format corpus
docker compose exec backend python -m app.scripts.seed

# Run full 5-config ablation benchmark + stress tests + charts
docker compose exec backend python -m app.scripts.run_evaluation
```

**Demo Logins** (password: `DemoPass123!`):
- Admin: `admin@demo.com` (full access + Restricted + user management + approvals)
- Manager: `manager@demo.com` (Finance Confidential + approvals + audit)
- Employee: `employee@demo.com` (Engineering + Internal + Public)
- Guest: `guest@demo.com` (Public documents only)

---

## Key Environment Variables

See [`.env.example`](.env.example) for the complete list:
- `DATABASE_URL` — PostgreSQL 16 + pgvector URL
- `JWT_SECRET_KEY` — signing secret (min 32 chars in production)
- `EMBEDDING_PROVIDER` — `local` (default), `gemini`, `openai`, `hash`
- `LLM_PROVIDER` — `extractive` (default, zero paid keys), `gemini`, `openai`, `anthropic`
- `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` — optional cloud AI keys
- `RERANKER_ENABLED` — `true` (default) / `false`
- `VITE_API_BASE_URL` — backend API URL for frontend

---

## Project Structure

```
enterprise-knowledge-intelligence/
├── backend/          # FastAPI, SQLAlchemy 2, Alembic, parsing, RAG, verification, agents, tests
├── frontend/         # React 18 + TypeScript + Vite + Tailwind CSS (11 pages)
├── e2e/              # Playwright E2E core flows
├── data/             # sample_corpus/, benchmark.json, eval_results/
├── docs/             # ARCHITECTURE, API, SCHEMA, GUIDES, EVALUATION_REPORT, DOCX/PDF/PPTX, VIVA_QA
├── docker-compose.yml
├── render.yaml
├── vercel.json
└── .github/workflows/ci.yml
```

---

## Documentation Index

- [Architecture & Mermaid Diagrams](docs/ARCHITECTURE.md)
- [API Documentation](docs/API_DOCUMENTATION.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [User Guide](docs/USER_GUIDE.md)
- [Developer Guide](docs/DEVELOPER_GUIDE.md)
- [Evaluation Report](docs/EVALUATION_REPORT.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Viva Q&A (30 Questions)](docs/VIVA_QA.md)
- [Academic Project Report (DOCX)](docs/PROJECT_REPORT.docx) · [(PDF)](docs/PROJECT_REPORT.pdf)
- [Presentation Slides (PPTX)](docs/PRESENTATION.pptx)

---

## License

Released under the [MIT License](LICENSE).
