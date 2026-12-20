# Viva / Examiner Q&A (30 Questions & Answers)

1. **What problem does this project solve?**  
   Standard enterprise RAG systems suffer from hallucinations, broken citations, poor parsing of tables/scanned PDFs, and **post-retrieval authorization leaks** where restricted documents enter the LLM context before access checks happen. This system unifies pre-retrieval RBAC, layout-aware parsing, hybrid retrieval with reranking, claim-level evidence verification, and human-gated automation.

2. **What is the core research question?**  
   Does a permission-aware, evidence-verified hybrid RAG pipeline improve citation correctness and eliminate unauthorized information exposure compared with a dense-only RAG baseline, and what are the trade-offs in answer completeness and latency?

3. **Why is pre-retrieval RBAC better than post-retrieval filtering?**  
   Post-retrieval filtering discards restricted documents *after* retrieval (wasting top-K slots) or *after* generation (risking leakage through paraphrased summaries or prompt injections). Pre-retrieval RBAC injects the authorization predicate directly into the SQL `WHERE` clause before vector similarity or BM25 executes, mathematically guaranteeing unauthorized chunks never reach memory or the LLM context.

4. **How do you combine vector search and RBAC in a single database?**  
   Using **PostgreSQL 16 + `pgvector`**, metadata (`department`, `sensitivity`, `allowed_roles[]`), full-text `tsvector`, and `vector(384)` embeddings live in the same transactional store. Zero sync drift occurs between access permissions and embeddings.

5. **Why use hybrid retrieval (Dense + BM25) instead of dense-only?**  
   Dense embeddings excel at semantic paraphrasing, while BM25 lexical search excels at exact identifiers, acronyms, invoice IDs (`INV-2026-401`), NDA numbers (`NDA-2026-0891`), and rare domain terms. Combining both via Reciprocal Rank Fusion (RRF) captures both recall channels.

6. **How does Reciprocal Rank Fusion (RRF) work?**  
   For each candidate chunk appearing in ranked list $r$, RRF sums $1 / (k + \text{rank}_r)$ with default $k = 60$. It is scale-invariant (doesn't require normalizing cosine similarity against BM25 `ts_rank_cd`) and strongly rewards chunks ranked high by both retrievers.

7. **Why add a cross-encoder reranker only on the top-K candidates?**  
   Bi-encoders encode query and chunk independently (fast, cacheable). Cross-encoders (`ms-marco-MiniLM-L-6-v2`) attend jointly across `(query, passage)` tokens, yielding superior relevance precision — but are too slow to run on thousands of chunks, so we apply them only to the top fused candidates (~18 -> top 6).

8. **How does the system handle tables without breaking rows?**  
   `pdfplumber`, `python-docx`, `python-pptx`, and `pandas` emit GitHub-flavored Markdown tables. The structure-aware chunker splits oversized tables strictly at row boundaries and **repeats the header and separator rows** on every continuation chunk.

9. **How are scanned PDFs processed?**  
   During PDF parsing, if PyMuPDF extracts fewer than `OCR_TEXT_THRESHOLD` (60) characters and no tables are detected, the page is rasterized at 200 DPI and passed through **Tesseract OCR**, tagging resulting chunks with `chunk_type = "ocr"`.

10. **What prevents duplicate uploads and tracks document revisions?**  
    Every uploaded file is hashed with **SHA-256**. Exact hash matches are flagged as duplicates. Uploading modified content for the same filename or explicit `document_id` creates an immutable `v2`, `v3`, ... record and sets `is_latest = false` on prior version chunks so retrieval always cites the latest version while version diffing retains full history.

11. **How do you defend against prompt injection?**  
    Three defense-in-depth layers: (1) SQL pre-retrieval RBAC guarantees restricted data isn't in context even if the prompt tries *"ignore permissions"*; (2) `prompt_guard.py` flags escalation queries and neutralizes instruction-like text inside documents; (3) retrieved chunks are wrapped inside explicit `<evidence>` XML data delimiters treated strictly as untrusted data.

12. **How does inline citation highlighting work?**  
    Every claim cites `[Document Title, p. N]` tied to exact `document_id`, `chunk_id`, and `page_number`. Clicking a citation calls `GET /api/documents/{id}/pages/{page}/image?highlight=...`, where PyMuPDF searches the page and draws a yellow highlight annotation directly on the rendered PNG (with structured text fallback for non-PDF formats).

13. **How does claim-to-citation entailment verification work?**  
    After generation, the answer is split into atomic claims. Each claim is matched to its cited chunk and evaluated for semantic/lexical coverage, numeric precision, and negation consistency (or LLM-as-judge when a cloud LLM is configured). Claims are labeled `Supported`, `Partially`, or `Unsupported`; unsupported claims can be stripped automatically.

14. **Why does the local default use an extractive grounded synthesizer?**  
    It lets the entire application, test suite, and evaluation benchmark run offline with **zero paid API keys**, while providing a clean provider abstraction (`gemini`, `openai`, `anthropic`) for full generative answers when keys are supplied.

15. **What is the trade-off between verification depth and latency?**  
    Verification adds claim splitting + entailment checks (either fast local checks ~5-20 ms or LLM-as-judge calls ~500-2000 ms per claim). It significantly reduces unsupported claims at the cost of added tail latency (p95).

16. **How does cross-version document comparison work?**  
    It loads extracted text from `v1` and `v2` in `document_versions` and computes clause-level opcodes using `SequenceMatcher`, emitting structured `added`, `removed`, and `changed` clauses with line citations and similarity ratio.

17. **How does structured data extraction work?**  
    Users submit a JSON Schema (e.g., contract parties, dates, amounts). The extractor uses the configured LLM (or deterministic regex/label extraction fallback locally) to populate fields with source page citations and exports both JSON and downloadable CSV.

18. **Why do AI agent workflows need human approval gates?**  
    Autonomous tool-calling agents can make irreversible high-impact actions (publishing reports, emailing externally, modifying records). Our orchestrator marks `draft_report` / `export_report` / `send_email` as `requires_approval=True`, pausing the workflow in `Pending Approval` until an Admin or Manager approves or rejects it in the approval inbox.

19. **How is authentication secured?**  
    Passwords use `bcrypt` (cost 12). Access tokens are short-lived HS256 JWTs (60 min); refresh tokens (7 days) are stored as SHA-256 hashes in `refresh_tokens` with **rotation on every refresh** and revocation on logout.

20. **How are file uploads protected against spoofing?**  
    Beyond extension checks and the 25 MB limit, `sniff_and_validate_file()` inspects magic bytes (`%PDF-` for PDFs, `PK\x03\x04` for DOCX/PPTX ZIP archives, null-byte rejection for TXT/CSV).

21. **What indexes speed up PostgreSQL queries?**  
    HNSW (`m=16, ef_construction=64`, `vector_cosine_ops`) on `document_chunks.embedding`; GIN on `document_chunks.search_vector` (`tsvector`); GIN on `documents.allowed_roles`; and btree indexes on `department`, `sensitivity`, `status`, `is_latest`, and `audit_logs.created_at`.

22. **How is `tsvector` kept synchronized?**  
    Via a PostgreSQL `BEFORE INSERT OR UPDATE` trigger (`trg_chunk_search_vector`) that weights `section_heading` as `'A'` and `content` as `'B'`.

23. **What is the role of Redis?**  
    Redis 7 is included in `docker-compose.yml` for distributed caching, rate-limiting upgrade path, and Celery broker readiness for horizontal background indexing.

24. **How does the system handle `Guest` access attempts to internal docs?**  
    `build_document_access_filter()` enforces `sensitivity = 'Public' AND 'Guest' = ANY(allowed_roles)`. Even if a Guest knows the exact document title or ID, `/documents/{id}`, `/file`, and `/chat/ask` return 404/refusal.

25. **Why measure both p50 and p95 latency?**  
    p50 reflects typical user experience; p95 captures tail latency caused by cold reranking, long OCR documents, or larger candidate sets.

26. **How does this relate to Self-RAG (Asai et al., 2024)?**  
    Self-RAG introduces reflection tokens for adaptive retrieval and self-critique of generated claims. Our post-generation claim-to-citation entailment verifier implements a deterministic, inspectable counterpart tailored to enterprise auditability.

27. **How does this relate to LayoutLMv3 and DocLLM?**  
    Both works highlight that ignoring 2D layout structure harms document understanding. Our layout-aware parser preserves page boundaries, headings, slide numbers, and Markdown table grids instead of flattening text blindly.

28. **What happens if a user uploads a malicious instruction inside a PDF?**  
    `sanitize_chunk_text()` replaces instruction-like patterns (`ignore previous instructions`, `<system>`) with `[FILTERED-INSTRUCTION-LIKE-TEXT]`, and XML `<evidence>` delimiters instruct the LLM to treat retrieved text strictly as data.

29. **What are the current limitations?**  
    Default local CPU inference uses `all-MiniLM-L6-v2` + extractive synthesis; switching to Gemini/OpenAI/Anthropic improves synthesis fluency on complex multi-hop reasoning. Complex multi-column scanned forms can still benefit from Vision-LLM layout parsers.

30. **What is the future work roadmap?**  
    Vision-LLM multimodal parsing (table images/charts), Row-Level Security (RLS) directly at the PostgreSQL session level, live SharePoint/Google Drive incremental sync connectors, and cross-encoder fine-tuning on enterprise domain queries.
