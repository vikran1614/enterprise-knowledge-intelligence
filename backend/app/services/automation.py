"""Document automation services: summarization, cross-version diff, and JSON-schema extraction."""

import csv
import difflib
import io
import json
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rbac import can_user_access_document
from app.models.document import Document, DocumentChunk, DocumentVersion
from app.models.user import User
from app.services.llm import get_llm_provider

_SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_DATE_RE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"\$\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?(?:\s*(?:million|billion|M|B|K|USD))?", re.IGNORECASE)
_PCT_RE = re.compile(r"\b\d+(?:\.\d+)?%\b")


def summarize_document(db: Session, doc: Document, mode: str = "executive") -> dict:
    """Generate a grounded, cited summary of an accessible document."""
    chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc.id, DocumentChunk.is_latest.is_(True))
        .order_by(DocumentChunk.page_number.asc(), DocumentChunk.chunk_index.asc())
    ).all()
    if not chunks:
        return {"document_id": str(doc.id), "title": doc.title, "mode": mode, "summary": "No indexed content found.", "citations": []}

    llm = get_llm_provider()
    citations = [
        {
            "document_id": str(doc.id),
            "doc_title": doc.title,
            "page_number": c.page_number,
            "section_heading": c.section_heading,
            "snippet": c.content[:240],
        }
        for c in chunks[:8]
    ]

    if llm.model_name != "local-extractive-synthesizer":
        context = "\n\n".join(f"[p. {c.page_number}] {c.content}" for c in chunks[:14])
        instruction = {
            "executive": "Write a concise 1-paragraph executive summary (4-6 sentences) citing [Document, p. N].",
            "detailed": "Write a structured detailed summary covering key sections, figures, and policies, citing [Document, p. N].",
            "bullet": "Write 6-10 crisp bullet points highlighting key facts, rules, and figures, each citing [Document, p. N].",
        }.get(mode, "Write a concise summary citing [Document, p. N].")
        summary_text = llm.generate(
            "You summarize enterprise documents strictly from provided text. Never fabricate facts.",
            f"Document: {doc.title}\n\n{context}\n\nTask: {instruction}",
            temperature=0.1,
        )
    else:
        # Local deterministic summarization picking salient sentences per section/page
        selected: list[str] = []
        seen: set[str] = set()
        limit = {"executive": 4, "bullet": 8, "detailed": 10}.get(mode, 5)
        for ch in chunks:
            for s in _SENT_RE.split(ch.content.replace("|", " ").replace("---", "")):
                clean = re.sub(r"\s+", " ", s).strip(" -*•")
                if len(clean) < 35 or clean.lower()[:80] in seen:
                    continue
                seen.add(clean.lower()[:80])
                selected.append(f"{clean.rstrip('.')}. [{doc.title}, p. {ch.page_number}]")
                break
            if len(selected) >= limit:
                break
        if mode == "bullet":
            summary_text = "\n".join(f"- {line}" for line in selected)
        elif mode == "executive":
            summary_text = " ".join(selected)
        else:
            summary_text = "\n\n".join(selected)

    return {
        "document_id": str(doc.id),
        "title": doc.title,
        "version": doc.current_version,
        "mode": mode,
        "model_used": llm.model_name,
        "summary": summary_text,
        "citations": citations,
    }


def _split_clauses(text: str) -> list[str]:
    """Split document text into clean normalized lines/clauses for diffing."""
    clauses: list[str] = []
    for line in (text or "").splitlines():
        s = re.sub(r"\s+", " ", line).strip()
        if len(s) >= 8 and not s.startswith("--- Page "):
            clauses.append(s)
    return clauses


def compare_versions(
    db: Session,
    doc_a: Document,
    version_a: int | None,
    doc_b: Document,
    version_b: int | None,
) -> dict:
    """Compute added, removed, and changed clauses between two versions or two documents."""
    va_num = version_a or max(1, doc_a.current_version - 1 if doc_a.id == doc_b.id and doc_a.current_version > 1 else doc_a.current_version)
    vb_num = version_b or doc_b.current_version

    ver_a = db.scalar(select(DocumentVersion).where(DocumentVersion.document_id == doc_a.id, DocumentVersion.version == va_num))
    ver_b = db.scalar(select(DocumentVersion).where(DocumentVersion.document_id == doc_b.id, DocumentVersion.version == vb_num))
    if not ver_a or not ver_b:
        raise ValueError("One or both requested document versions were not found.")

    lines_a = _split_clauses(ver_a.extracted_text or "")
    lines_b = _split_clauses(ver_b.extracted_text or "")

    matcher = difflib.SequenceMatcher(None, lines_a, lines_b)
    added: list[dict] = []
    removed: list[dict] = []
    changed: list[dict] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        elif tag == "insert":
            for j in range(j1, j2):
                added.append({"text": lines_b[j], "citation": f"[{doc_b.title} v{vb_num}, line {j + 1}]"})
        elif tag == "delete":
            for i in range(i1, i2):
                removed.append({"text": lines_a[i], "citation": f"[{doc_a.title} v{va_num}, line {i + 1}]"})
        elif tag == "replace":
            pair_count = min(i2 - i1, j2 - j1)
            for k in range(pair_count):
                changed.append(
                    {
                        "before": lines_a[i1 + k],
                        "after": lines_b[j1 + k],
                        "citation_before": f"[{doc_a.title} v{va_num}, line {i1 + k + 1}]",
                        "citation_after": f"[{doc_b.title} v{vb_num}, line {j1 + k + 1}]",
                    }
                )
            for i in range(i1 + pair_count, i2):
                removed.append({"text": lines_a[i], "citation": f"[{doc_a.title} v{va_num}, line {i + 1}]"})
            for j in range(j1 + pair_count, j2):
                added.append({"text": lines_b[j], "citation": f"[{doc_b.title} v{vb_num}, line {j + 1}]"})

    similarity = round(matcher.ratio(), 4)
    return {
        "doc_a": {"id": str(doc_a.id), "title": doc_a.title, "version": va_num},
        "doc_b": {"id": str(doc_b.id), "title": doc_b.title, "version": vb_num},
        "similarity_ratio": similarity,
        "summary": (
            f"Comparison between '{doc_a.title}' (v{va_num}) and '{doc_b.title}' (v{vb_num}): "
            f"{len(added)} added, {len(removed)} removed, {len(changed)} modified clauses "
            f"({round(similarity * 100, 1)}% textual similarity)."
        ),
        "counts": {"added": len(added), "removed": len(removed), "changed": len(changed)},
        "added": added[:100],
        "removed": removed[:100],
        "changed": changed[:100],
    }


def _heuristic_extract_field(field_name: str, field_spec: dict, chunks: list[DocumentChunk], doc_title: str) -> tuple[object, str]:
    """Deterministic field extraction using label matching, regexes, and type hints."""
    full_pairs = [(c.page_number, c.content) for c in chunks]
    fname_lower = field_name.lower().replace("_", " ")
    ftype = (field_spec.get("type") or "string").lower() if isinstance(field_spec, dict) else "string"

    # Special semantic patterns
    if any(k in fname_lower for k in ("date", "effective", "expiry", "deadline")):
        for page, text in full_pairs:
            # Prefer line containing the field keyword
            for line in text.splitlines():
                if any(w in line.lower() for w in fname_lower.split() if len(w) > 3):
                    m = _DATE_RE.search(line)
                    if m:
                        return m.group(0), f"[{doc_title}, p. {page}]"
        for page, text in full_pairs:
            m = _DATE_RE.search(text)
            if m:
                return m.group(0), f"[{doc_title}, p. {page}]"

    if any(k in fname_lower for k in ("amount", "value", "price", "budget", "cost", "fee", "salary", "revenue", "total")):
        found: list[str] = []
        cite = ""
        for page, text in full_pairs:
            for m in _AMOUNT_RE.findall(text):
                if m not in found:
                    found.append(m)
                    if not cite:
                        cite = f"[{doc_title}, p. {page}]"
        if ftype == "array":
            return found[:10], cite
        if found:
            return found[0], cite

    if any(k in fname_lower for k in ("rate", "percent", "sla", "uptime", "discount")):
        for page, text in full_pairs:
            m = _PCT_RE.search(text)
            if m:
                return m.group(0), f"[{doc_title}, p. {page}]"

    # Label: Value lookup across lines
    keywords = [w for w in fname_lower.split() if len(w) >= 3]
    matches: list[str] = []
    cite = ""
    for page, text in full_pairs:
        for line in text.splitlines():
            clean = line.strip()
            if not clean:
                continue
            low = clean.lower()
            if ":" in clean and any(k in low.split(":", 1)[0] for k in keywords):
                val = clean.split(":", 1)[1].strip(" |.")
                if val:
                    matches.append(val)
                    if not cite:
                        cite = f"[{doc_title}, p. {page}]"
            elif "|" in clean and any(k in low for k in keywords) and "---" not in clean:
                matches.append(clean.strip("| ").replace(" | ", ", "))
                if not cite:
                    cite = f"[{doc_title}, p. {page}]"

    if ftype == "array":
        return matches[:8], cite
    if matches:
        return matches[0][:240], cite
    return None, ""


def extract_structured_data(db: Session, doc: Document, json_schema: dict) -> dict:
    """Extract structured JSON conforming to a user-provided JSON Schema with citations."""
    chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc.id, DocumentChunk.is_latest.is_(True))
        .order_by(DocumentChunk.page_number.asc(), DocumentChunk.chunk_index.asc())
    ).all()

    properties = json_schema.get("properties", json_schema) if isinstance(json_schema, dict) else {}
    if not isinstance(properties, dict):
        raise ValueError("JSON schema must be a JSON object or include a 'properties' object.")

    llm = get_llm_provider()
    extracted: dict[str, object] = {}
    field_citations: dict[str, str] = {}

    if llm.model_name != "local-extractive-synthesizer" and chunks:
        context = "\n\n".join(f"[p. {c.page_number}] {c.content}" for c in chunks[:14])
        prompt = (
            f"Extract data matching this JSON schema from the document.\n"
            f"Return ONLY JSON with keys: {{\"data\": {{...}}, \"citations\": {{\"field\": \"[{doc.title}, p. N]\"}}}}.\n"
            f"Schema:\n{json.dumps(json_schema, indent=2)}\n\n"
            f"Document:\n{context}"
        )
        try:
            raw = llm.generate(
                "You extract structured data strictly from the provided document. Use null for missing fields.",
                prompt,
                temperature=0.0,
            )
            start, end = raw.find("{"), raw.rfind("}")
            if start != -1 and end != -1:
                parsed = json.loads(raw[start : end + 1])
                if isinstance(parsed.get("data"), dict):
                    extracted = parsed["data"]
                    field_citations = parsed.get("citations", {}) if isinstance(parsed.get("citations"), dict) else {}
        except Exception:
            extracted = {}

    if not extracted:
        for field_name, spec in properties.items():
            val, cite = _heuristic_extract_field(field_name, spec if isinstance(spec, dict) else {}, chunks, doc.title)
            extracted[field_name] = val
            if cite:
                field_citations[field_name] = cite

    # Build CSV string representation
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["field", "value", "citation"])
    for k, v in extracted.items():
        val_str = json.dumps(v) if isinstance(v, (list, dict)) else ("" if v is None else str(v))
        writer.writerow([k, val_str, field_citations.get(k, "")])

    return {
        "document_id": str(doc.id),
        "title": doc.title,
        "version": doc.current_version,
        "model_used": llm.model_name,
        "extracted_data": extracted,
        "citations": field_citations,
        "csv_export": buf.getvalue(),
    }


def get_accessible_doc_or_raise(db: Session, user: User, doc_id: uuid.UUID) -> Document:
    """Fetch a document and verify caller RBAC access."""
    doc = db.get(Document, doc_id)
    if not doc or not can_user_access_document(user, doc):
        raise PermissionError("Document not found or access denied.")
    return doc
