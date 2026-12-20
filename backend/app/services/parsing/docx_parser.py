"""DOCX parser preserving headings, paragraphs, tables (Markdown), and logical pages."""

from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.services.parsing.base import BaseParser, ParsedDocument, ParsedElement, rows_to_markdown_table


class DOCXParser(BaseParser):
    """Parse Microsoft Word (.docx) files preserving reading order and tables."""

    supported_extensions = (".docx",)

    def parse(self, file_path: str) -> ParsedDocument:
        doc = DocxDocument(file_path)
        elements: list[ParsedElement] = []
        current_heading: str | None = None
        buffer: list[str] = []
        page_num = 1
        words_on_page = 0

        def flush_buffer() -> None:
            nonlocal buffer
            if buffer:
                elements.append(
                    ParsedElement(
                        page_number=page_num,
                        content="\n\n".join(buffer),
                        element_type="text",
                        section_heading=current_heading,
                    )
                )
                buffer = []

        for child in doc.element.body.iterchildren():
            if isinstance(child, CT_P):
                para = Paragraph(child, doc)
                # Explicit page break check
                if 'w:type="page"' in child.xml:
                    flush_buffer()
                    page_num += 1
                    words_on_page = 0

                text = para.text.strip()
                if not text:
                    continue
                style_name = (para.style.name if para.style else "").lower()
                if "heading" in style_name or style_name == "title":
                    flush_buffer()
                    current_heading = text
                else:
                    buffer.append(text)
                    words_on_page += len(text.split())
                    if words_on_page >= 450:
                        flush_buffer()
                        page_num += 1
                        words_on_page = 0
            elif isinstance(child, CT_Tbl):
                flush_buffer()
                tbl = Table(child, doc)
                rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
                md = rows_to_markdown_table(rows)
                if md:
                    elements.append(
                        ParsedElement(
                            page_number=page_num,
                            content=md,
                            element_type="table",
                            section_heading=current_heading,
                        )
                    )

        flush_buffer()
        return ParsedDocument(elements=elements, page_count=max(page_num, 1), ocr_used=False)
