"""Abstract base classes and structured output types for document parsers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ParsedElement:
    """Single layout element extracted from a document page or slide."""

    page_number: int
    content: str
    element_type: str = "text"  # text | table | ocr
    section_heading: str | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class ParsedDocument:
    """Complete structured representation of a parsed document version."""

    elements: list[ParsedElement] = field(default_factory=list)
    page_count: int = 1
    ocr_used: bool = False

    @property
    def full_text(self) -> str:
        """Return concatenated text across all elements for diffing and previews."""
        parts: list[str] = []
        current_page = None
        for el in self.elements:
            if el.page_number != current_page:
                current_page = el.page_number
                parts.append(f"\n--- Page {current_page} ---")
            if el.section_heading:
                parts.append(f"## {el.section_heading}")
            parts.append(el.content)
        return "\n\n".join(parts).strip()


def rows_to_markdown_table(rows: list[list[object]]) -> str:
    """Convert a 2D list of table cells into a clean GitHub-flavored Markdown table."""
    if not rows:
        return ""
    cleaned: list[list[str]] = []
    for row in rows:
        cleaned.append([str(c if c is not None else "").replace("\n", " ").replace("|", "\\|").strip() for c in row])
    max_cols = max((len(r) for r in cleaned), default=0)
    if max_cols == 0:
        return ""
    normalized = [r + [""] * (max_cols - len(r)) for r in cleaned]
    header = normalized[0]
    if not any(header):
        header = [f"Col {i + 1}" for i in range(max_cols)]
    separator = ["---"] * max_cols
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(separator) + " |",
    ]
    for data_row in normalized[1:]:
        if any(cell for cell in data_row):
            lines.append("| " + " | ".join(data_row) + " |")
    return "\n".join(lines)


class BaseParser(ABC):
    """Interface implemented by every file-format parser."""

    supported_extensions: tuple[str, ...] = ()

    @abstractmethod
    def parse(self, file_path: str) -> ParsedDocument:
        """Parse a file from disk into structured page-aware elements."""
