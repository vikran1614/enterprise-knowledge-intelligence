"""PPTX parser preserving slide numbers, titles, text blocks, tables, and speaker notes."""

from pptx import Presentation

from app.services.parsing.base import BaseParser, ParsedDocument, ParsedElement, rows_to_markdown_table


class PPTXParser(BaseParser):
    """Parse PowerPoint (.pptx) decks slide by slide."""

    supported_extensions = (".pptx",)

    def parse(self, file_path: str) -> ParsedDocument:
        prs = Presentation(file_path)
        elements: list[ParsedElement] = []

        for slide_idx, slide in enumerate(prs.slides, start=1):
            slide_title = (
                slide.shapes.title.text.strip()
                if slide.shapes.title and slide.shapes.title.text
                else f"Slide {slide_idx}"
            )
            text_parts: list[str] = []

            for shape in slide.shapes:
                if shape.has_text_frame:
                    txt = shape.text_frame.text.strip()
                    if txt and txt != slide_title:
                        text_parts.append(txt)
                if shape.has_table:
                    rows = [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
                    md = rows_to_markdown_table(rows)
                    if md:
                        elements.append(
                            ParsedElement(
                                page_number=slide_idx,
                                content=md,
                                element_type="table",
                                section_heading=slide_title,
                                metadata={"slide_number": slide_idx},
                            )
                        )

            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    text_parts.append(f"Speaker Notes: {notes}")

            if text_parts:
                elements.append(
                    ParsedElement(
                        page_number=slide_idx,
                        content="\n\n".join(text_parts),
                        element_type="text",
                        section_heading=slide_title,
                        metadata={"slide_number": slide_idx},
                    )
                )

        return ParsedDocument(elements=elements, page_count=max(len(prs.slides), 1), ocr_used=False)
