"""Plain-text and Markdown parser preserving headings and logical pages."""

import re
from pathlib import Path

from app.services.parsing.base import BaseParser, ParsedDocument, ParsedElement

_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")


class TXTParser(BaseParser):
    """Parse UTF-8/Latin-1 text and Markdown documents."""

    supported_extensions = (".txt", ".md")

    def parse(self, file_path: str) -> ParsedDocument:
        raw = Path(file_path).read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1", errors="replace")

        lines = text.splitlines()
        elements: list[ParsedElement] = []
        current_heading: str | None = None
        buffer: list[str] = []
        page_num = 1
        words_on_page = 0

        def flush() -> None:
            nonlocal buffer
            content = "\n".join(buffer).strip()
            if content:
                elements.append(
                    ParsedElement(
                        page_number=page_num,
                        content=content,
                        element_type="text",
                        section_heading=current_heading,
                    )
                )
            buffer = []

        for line in lines:
            stripped = line.strip()
            m = _MD_HEADING_RE.match(stripped)
            if m:
                flush()
                current_heading = m.group(2).strip()
                continue
            if stripped == "\f":
                flush()
                page_num += 1
                words_on_page = 0
                continue
            buffer.append(line)
            words_on_page += len(stripped.split())
            if words_on_page >= 450 and not stripped:
                flush()
                page_num += 1
                words_on_page = 0

        flush()
        return ParsedDocument(elements=elements, page_count=max(page_num, 1), ocr_used=False)
