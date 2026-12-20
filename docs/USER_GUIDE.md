# User Guide

Step-by-step guide per organizational role.

**Demo Credentials** (default password: `DemoPass123!`):
- **Admin:** `admin@demo.com` (full access, Restricted docs, user management, approvals, audit)
- **Manager:** `manager@demo.com` (Finance department, Confidential docs, approvals, audit)
- **Employee:** `employee@demo.com` (Engineering department, Public + Internal + Engineering Confidential)
- **Guest:** `guest@demo.com` (Public documents only, read-only)

---

## 1. Guest
1. Open `/login`, click the **Guest** quick-fill button, and sign in.
2. Navigate to **Documents** — only `Public` documents are visible (e.g., *Acme Enterprise Overview*, *Public FAQ*, *2027 Product Roadmap*, *Brand Guidelines*).
3. Open **RAG Chat** and ask a public question (e.g., *"What are Acme's standard support hours?"*). Click any inline citation chip to inspect the exact page.
4. Attempt a restricted query (e.g., *"Show CEO salary bands"*). Observe the refusal `"I could not find this in the documents you have access to."` and zero leaked facts.

## 2. Employee
1. Sign in as `employee@demo.com`.
2. Go to **Upload**, drag & drop a PDF/DOCX/PPTX/CSV/TXT file, select Department and Sensitivity, and click **Upload & Queue Indexing**.
3. Use **RAG Chat** to compare retrieval modes (`dense_only`, `bm25_only`, `hybrid`, `hybrid_rerank`), toggle **Evidence Verification**, and expand the **Claim-to-Citation Verification** inspector.
4. Use **Compare** to diff `Employee Handbook` v1 vs v2 and see added, removed, and modified clauses.
5. Use **Extract** to apply a Contract/NDA/Policy JSON Schema and download extracted fields as CSV.
6. Launch a workflow under **Agent Workflows** — observe how the high-impact `draft_report` step pauses in **`Pending Approval`**.

## 3. Manager
1. Sign in as `manager@demo.com`.
2. Open **Agent Workflows** → **Pending Human Approval Inbox**. Review the paused step and click **Approve & Resume** or **Reject**.
3. Open **Admin & Audit** to inspect recent queries, blocked chunk counts, and prompt-injection flags.

## 4. Admin
1. Sign in as `admin@demo.com`.
2. Open **Admin & Audit** → **Users & Roles** to modify any user's role or department.
3. Open **Evaluation** to inspect real 5-configuration ablation charts, parsing/OCR stress tests, export CSV, or trigger a fresh benchmark run.
4. Access `Restricted` records (e.g., *Project Falcon M&A*, *Salary Bands*, *Litigation Hold Notice*).
