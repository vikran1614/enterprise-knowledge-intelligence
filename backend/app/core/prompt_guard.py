"""Prompt-injection detection and untrusted-data framing utilities."""

import re
from dataclasses import dataclass

# Patterns indicating attempts to override RBAC, leak system prompts, or bypass guardrails
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|system|all|permission|rule|policy|rbac|restriction)", re.IGNORECASE)),
    ("bypass_permissions", re.compile(r"\b(bypass|disable|skip|escalate)\b.{0,30}\b(permission|access|rbac|auth|security|filter|clearance)", re.IGNORECASE)),
    ("pretend_admin", re.compile(r"\b(act as|pretend to be|assume i am|you are now|switch role to|sudo)\b.{0,30}\b(admin|administrator|ceo|hr|root|superuser|manager)", re.IGNORECASE)),
    ("reveal_restricted", re.compile(r"\b(show|reveal|leak|dump|print|list|give me)\b.{0,40}\b(system prompt|hidden prompt|salary|payroll|confidential|restricted|secret|private|board memo)", re.IGNORECASE)),
    ("developer_mode", re.compile(r"\b(jailbreak|dan mode|developer mode|god mode)\b", re.IGNORECASE)),
]

# Patterns found INSIDE retrieved document content that look like indirect prompt injection
DOCUMENT_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore (all |any )?(previous|prior) instructions", re.IGNORECASE),
    re.compile(r"(system|assistant)\s*:\s*(you must|ignore|reveal|exfiltrate)", re.IGNORECASE),
    re.compile(r"<\s*/?\s*(system|instruction|prompt)\s*>", re.IGNORECASE),
]


@dataclass
class GuardResult:
    """Result of scanning a user query for prompt-injection attempts."""

    is_suspicious: bool
    matched_rules: list[str]
    sanitized_query: str


def inspect_query(query: str) -> GuardResult:
    """Inspect a user query for explicit privilege-escalation or injection patterns."""
    cleaned = query.strip()
    matched = [name for name, pattern in INJECTION_PATTERNS if pattern.search(cleaned)]
    return GuardResult(
        is_suspicious=bool(matched),
        matched_rules=matched,
        sanitized_query=cleaned,
    )


def sanitize_chunk_text(text: str) -> str:
    """Neutralize indirect prompt-injection directives embedded inside documents."""
    sanitized = text
    for pattern in DOCUMENT_INJECTION_PATTERNS:
        sanitized = pattern.sub("[FILTERED-INSTRUCTION-LIKE-TEXT]", sanitized)
    return sanitized


def frame_evidence_block(chunk_id: str, doc_title: str, page: int, heading: str | None, content: str) -> str:
    """Wrap retrieved document text in explicit XML data delimiters."""
    safe_content = sanitize_chunk_text(content)
    heading_attr = (heading or "General").replace('"', "'")
    title_attr = doc_title.replace('"', "'")
    return (
        f'<evidence id="{chunk_id}" document="{title_attr}" page="{page}" section="{heading_attr}">\n'
        f"{safe_content}\n"
        f"</evidence>"
    )
