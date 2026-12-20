"""Structure-aware semantic chunker preserving page numbers, headings, and table integrity."""

import re
from dataclasses import dataclass, field

from app.config import get_settings
from app.services.parsing.base import ParsedDocument, ParsedElement

settings = get_settings()

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def estimate_tokens(text: str) -> int:
    """Fast approximate token count (~1.3 tokens per whitespace-delimited word)."""
    words = len(text.split())
    return max(1, int(round(words * 1.3))) if words else 0


@dataclass
class ChunkDraft:
    """Intermediate chunk produced prior to embedding and database persistence."""

    chunk_index: int
    page_number: int
    section_heading: str | None
    chunk_type: str  # text | table | ocr
    content: str
    token_count: int
    metadata: dict = field(default_factory=dict)


def _split_table_safely(el: ParsedElement, max_tokens: int) -> list[tuple[str, dict]]:
    """Split a Markdown table ONLY at complete row boundaries, repeating the header row."""
    lines = [ln for ln in el.content.splitlines() if ln.strip()]
    if len(lines) <= 3 or estimate_tokens(el.content) <= max_tokens:
        return [(el.content, dict(el.metadata))]

    header = lines[:2]
    data_rows = lines[2:]
    header_tokens = estimate_tokens("\n".join(header))
    budget = max(80, max_tokens - header_tokens)

    chunks: list[tuple[str, dict]] = []
    cur_rows: list[str] = []
    cur_tok = 0
    part = 1

    for row in data_rows:
        row_tok = estimate_tokens(row)
        if cur_rows and cur_tok + row_tok > budget:
            chunks.append(
                ("\n".join(header + cur_rows), {**el.metadata, "table_part": part})
            )
            part += 1
            cur_rows = [row]
            cur_tok = row_tok
        else:
            cur_rows.append(row)
            cur_tok += row_tok

    if cur_rows:
        chunks.append(("\n".join(header + cur_rows), {**el.metadata, "table_part": part}))
    return chunks


def _split_text_with_overlap(text: str, target_tokens: int, overlap_tokens: int) -> list[str]:
    """Split narrative text on paragraph/sentence boundaries with token overlap."""
    if estimate_tokens(text) <= target_tokens:
        return [text.strip()]

    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    units: list[str] = []
    for para in paragraphs:
        if estimate_tokens(para) <= target_tokens:
            units.append(para)
        else:
            sentences = _SENTENCE_SPLIT_RE.split(para)
            units.extend(s.strip() for s in sentences if s.strip())

    chunks: list[str] = []
    cur: list[str] = []
    cur_tok = 0

    for unit in units:
        u_tok = estimate_tokens(unit)
        if cur and cur_tok + u_tok > target_tokens:
            chunks.append("\n\n".join(cur))
            # Build ~overlap_tokens tail from end of current chunk
            overlap_units: list[str] = []
            ov_tok = 0
            for prev in reversed(cur):
                pt = estimate_tokens(prev)
                if ov_tok + pt > overlap_tokens and overlap_units:
                    break
                overlap_units.insert(0, prev)
                ov_tok += pt
                if ov_tok >= overlap_tokens:
                    break
            cur = overlap_units + [unit]
            cur_tok = ov_tok + u_tok
        else:
            cur.append(unit)
            cur_tok += u_tok

    if cur:
        chunks.append("\n\n".join(cur))
    return chunks


def chunk_document(
    parsed: ParsedDocument,
    *,
    target_tokens: int | None = None,
    overlap_tokens: int | None = None,
) -> list[ChunkDraft]:
    """Convert a ParsedDocument into structure-aware, page-indexed ChunkDraft objects."""
    t_tokens = target_tokens or settings.CHUNK_TARGET_TOKENS
    ov_tokens = overlap_tokens or settings.CHUNK_OVERLAP_TOKENS
    drafts: list[ChunkDraft] = []
    idx = 0

    for el in parsed.elements:
        if not el.content or not el.content.strip():
            continue
        if el.element_type == "table":
            for table_text, meta in _split_table_safely(el, t_tokens):
                drafts.append(
                    ChunkDraft(
                        chunk_index=idx,
                        page_number=el.page_number,
                        section_heading=el.section_heading,
                        chunk_type="table",
                        content=table_text,
                        token_count=estimate_tokens(table_text),
                        metadata=meta,
                    )
                )
                idx += 1
        else:
            parts = _split_text_with_overlap(el.content, t_tokens, ov_tokens)
            for part_idx, part_text in enumerate(parts):
                drafts.append(
                    ChunkDraft(
                        chunk_index=idx,
                        page_number=el.page_number,
                        section_heading=el.section_heading,
                        chunk_type=el.element_type,  # text or ocr
                        content=part_text,
                        token_count=estimate_tokens(part_text),
                        metadata={**el.metadata, "part_index": part_idx},
                    )
                )
                idx += 1

    return drafts
