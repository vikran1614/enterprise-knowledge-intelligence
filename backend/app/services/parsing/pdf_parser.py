"""PDF parser using PyMuPDF (text/headings), pdfplumber (tables), and Tesseract OCR fallback."""

import io
import re

import fitz  # PyMuPDF
import pdfplumber
from PIL import Image

from app.config import get_settings
from app.core.logging import get_logger
from app.services.parsing.base import BaseParser, ParsedDocument, ParsedElement, rows_to_markdown_table

logger = get_logger(__name__)
settings = get_settings()

_HEADING_RE = re.compile(r"^(\d+(\.\d+)*\.?\s+[A-Z].{2,80}|[A-Z][A-Z0-9\s,&/\-]{4,60})$")


def _detect_heading(block_text: str) -> str | None:
    first_line = block_text.strip().splitlines()[0].strip() if block_text.strip() else ""
    if 3 <= len(first_line) <= 90 and _HEADING_RE.match(first_line):
        return first_line
    return None


def _ocr_page_image(page: fitz.Page) -> str:
    """Render a PDF page to PNG and run Tesseract OCR."""
    try:
        import pytesseract

        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img)
        return text.strip()
    except Exception as exc:
        logger.warning("OCR fallback failed on page %s: %s", page.number + 1, exc)
        return ""


class PDFParser(BaseParser):
    """Layout-aware PDF parser preserving page numbers, headings, Markdown tables, and OCR text."""

    supported_extensions = (".pdf",)

    def parse(self, file_path: str) -> ParsedDocument:
        elements: list[ParsedElement] = []
        ocr_used = False
        tables_by_page: dict[int, list[str]] = {}

        # Extract structured tables with pdfplumber first
        try:
            with pdfplumber.open(file_path) as plumber_pdf:
                for page_idx, ppage in enumerate(plumber_pdf.pages, start=1):
                    extracted = ppage.extract_tables() or []
                    md_tables = []
                    for tbl in extracted:
                        if tbl and len(tbl) >= 2:
                            md = rows_to_markdown_table(tbl)
                            if md:
                                md_tables.append(md)
                    if md_tables:
                        tables_by_page[page_idx] = md_tables
        except Exception as exc:
            logger.warning("pdfplumber table extraction warning for %s: %s", file_path, exc)

        # Extract text blocks & OCR fallback with PyMuPDF
        doc = fitz.open(file_path)
        try:
            page_count = len(doc)
            current_heading: str | None = None

            for idx, page in enumerate(doc, start=1):
                raw_text = (page.get_text("text") or "").strip()
                page_tables = tables_by_page.get(idx, [])

                if len(raw_text) < settings.OCR_TEXT_THRESHOLD and not page_tables:
                    ocr_text = _ocr_page_image(page)
                    if ocr_text:
                        ocr_used = True
                        elements.append(
                            ParsedElement(
                                page_number=idx,
                                content=ocr_text,
                                element_type="ocr",
                                section_heading=current_heading or f"Scanned Page {idx}",
                                metadata={"source": "tesseract_ocr"},
                            )
                        )
                        continue

                # Group text blocks preserving headings
                blocks = page.get_text("blocks") or []
                text_parts: list[str] = []
                for blk in sorted(blocks, key=lambda b: (round(b[1], 1), round(b[0], 1))):
                    blk_text = (blk[4] or "").strip() if len(blk) >= 5 else ""
                    if not blk_text:
                        continue
                    heading = _detect_heading(blk_text)
                    if heading and len(blk_text.splitlines()) == 1:
                        if text_parts:
                            elements.append(
                                ParsedElement(
                                    page_number=idx,
                                    content="\n\n".join(text_parts),
                                    element_type="text",
                                    section_heading=current_heading,
                                )
                            )
                            text_parts = []
                        current_heading = heading
                    else:
                        text_parts.append(blk_text)

                if text_parts:
                    elements.append(
                        ParsedElement(
                            page_number=idx,
                            content="\n\n".join(text_parts),
                            element_type="text",
                            section_heading=current_heading,
                        )
                    )

                for t_idx, md_table in enumerate(page_tables, start=1):
                    elements.append(
                        ParsedElement(
                            page_number=idx,
                            content=md_table,
                            element_type="table",
                            section_heading=current_heading or f"Table {t_idx}",
                            metadata={"table_index": t_idx},
                        )
                    )
        finally:
            doc.close()

        return ParsedDocument(elements=elements, page_count=max(page_count, 1), ocr_used=ocr_used)
