# Changelog

All notable changes to the Enterprise Knowledge Intelligence & Document Automation System are documented here.

## [1.0.0] - 2026-12-20
### Added
- Full 6-stage Permission-Aware, Evidence-Verified RAG pipeline (FastAPI + PostgreSQL 16 + pgvector + React 18).
- JWT authentication (access + refresh rotation + revocation) with bcrypt hashing and 4-role / 5-department RBAC.
- Pre-retrieval SQL RBAC filtering enforced inside pgvector HNSW and tsvector GIN queries.
- Layout-aware parsers for PDF (PyMuPDF + pdfplumber + Tesseract OCR fallback), DOCX, PPTX, CSV, TXT.
- Structure-aware chunker preserving Markdown table row integrity and repeating headers.
- Hybrid retrieval (`dense_only`, `bm25_only`, `hybrid` RRF, `hybrid_rerank` cross-encoder).
- Grounded generation with XML `<evidence>` prompt-injection defense and clickable inline page citations with highlighted PNG preview.
- Claim-to-citation entailment verifier labeling claims `Supported` / `Partially` / `Unsupported`.
- Document automation: summarization (executive/detailed/bullet), cross-version diff (`v1` vs `v2`), JSON-schema extraction + CSV export.
- Tool-calling AI agent orchestrator with human approval gates (`Pending Approval` inbox).
- Immutable audit trail with Admin observability dashboard.
- 30-document multi-format sample corpus (+ 3 v2 versions), 110-query benchmark, 5-config ablation evaluator, parsing stress tests, and prompt-injection leak suite.
- Docker Compose, Render (`render.yaml`), Vercel (`vercel.json`), and GitHub Actions CI workflow.
- Complete documentation suite, academic report (`DOCX` & `PDF`), `PRESENTATION.pptx`, and 30-question Viva Q&A.
