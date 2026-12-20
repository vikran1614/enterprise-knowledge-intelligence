"""Tests for layout-aware parsers (PDF, scanned OCR, DOCX, PPTX, CSV, TXT) and structure-aware chunker."""

from pathlib import Path

from app.scripts.generate_corpus import (
    _write_csv,
    _write_docx,
    _write_pdf,
    _write_pptx,
    _write_scanned_pdf,
    _write_txt,
)
from app.services.chunking import chunk_document, estimate_tokens
from app.services.parsing.base import ParsedDocument, ParsedElement, rows_to_markdown_table
from app.services.parsing.registry import parse_file


def test_markdown_table_conversion():
    md = rows_to_markdown_table([["Name", "Value"], ["Alpha", "100"], ["Beta", "200|300"]])
    lines = md.splitlines()
    assert lines[0] == "| Name | Value |"
    assert lines[1] == "| --- | --- |"
    assert "\\|" in lines[3]


def test_multiformat_parsers_and_chunking(tmp_path: Path):
    # PDF with table
    pdf_path = tmp_path / "sample.pdf"
    _write_pdf(
        pdf_path,
        "Sample Spec",
        [
            {
                "heading": "1. Overview",
                "paragraphs": ["Enterprise RAG architecture improves groundedness and citation accuracy."],
                "table": [["ColA", "ColB"], ["Row1", "10"], ["Row2", "20"]],
            }
        ],
    )
    parsed_pdf = parse_file(str(pdf_path))
    assert parsed_pdf.page_count >= 1
    assert "Enterprise RAG" in parsed_pdf.full_text
    assert any(e.element_type == "table" for e in parsed_pdf.elements)

    # Scanned PDF OCR fallback
    scanned = tmp_path / "scanned.pdf"
    _write_scanned_pdf(scanned, ["CONFIDENTIAL NDA 2026", "Agreement Reference NDA-9988"])
    parsed_ocr = parse_file(str(scanned))
    assert parsed_ocr.page_count == 1
    # Either OCR extracted text (inside Docker with tesseract) or gracefully returned empty
    if parsed_ocr.ocr_used:
        assert "NDA" in parsed_ocr.full_text.upper()

    # DOCX
    docx_path = tmp_path / "policy.docx"
    _write_docx(
        docx_path,
        "HR Policy",
        [{"heading": "Leave", "paragraphs": ["Employees get 24 days leave."], "table": [["Type", "Days"], ["Annual", "24"]]}],
    )
    parsed_docx = parse_file(str(docx_path))
    assert "24 days leave" in parsed_docx.full_text
    assert any(e.element_type == "table" for e in parsed_docx.elements)

    # PPTX
    pptx_path = tmp_path / "deck.pptx"
    _write_pptx(pptx_path, [{"title": "Roadmap Q1", "bullets": ["Launch OCR"], "notes": "Internal speaker note"}])
    parsed_pptx = parse_file(str(pptx_path))
    assert "Launch OCR" in parsed_pptx.full_text
    assert "Internal speaker note" in parsed_pptx.full_text

    # CSV
    csv_path = tmp_path / "fin.csv"
    _write_csv(csv_path, ["Quarter", "Rev"], [[f"Q{i}", str(i * 100)] for i in range(1, 26)])
    parsed_csv = parse_file(str(csv_path))
    assert parsed_csv.page_count == 2  # 20 rows per group
    assert all(e.element_type == "table" for e in parsed_csv.elements)

    # TXT
    txt_path = tmp_path / "runbook.txt"
    _write_txt(txt_path, "# Runbook\n\n## Rollback\nRestart service and verify health endpoint.")
    parsed_txt = parse_file(str(txt_path))
    assert "Rollback" in parsed_txt.full_text
    assert len(chunk_document(parsed_txt)) >= 1


def test_chunker_never_splits_table_mid_row():
    header = ["ID", "Department", "Description", "Budget"]
    rows = [header] + [[f"R{i}", "Engineering", "Cloud infrastructure cluster node budget allocation", f"${i}0000"] for i in range(35)]
    md = rows_to_markdown_table(rows)
    doc = ParsedDocument(elements=[ParsedElement(page_number=2, content=md, element_type="table", section_heading="Budgets")])
    chunks = chunk_document(doc, target_tokens=160, overlap_tokens=30)
    assert len(chunks) >= 2
    for ch in chunks:
        assert ch.chunk_type == "table"
        assert ch.page_number == 2
        lines = ch.content.splitlines()
        # Every split chunk preserves table header + separator!
        assert lines[0].startswith("| ID |")
        assert lines[1].startswith("| ---")
        for row_line in lines[2:]:
            assert row_line.startswith("|") and row_line.endswith("|")


def test_chunker_narrative_overlap():
    text = " ".join([f"Sentence number {i} describes enterprise knowledge management best practices." for i in range(120)])
    doc = ParsedDocument(elements=[ParsedElement(page_number=3, content=text, element_type="text", section_heading="Intro")])
    chunks = chunk_document(doc, target_tokens=200, overlap_tokens=40)
    assert len(chunks) >= 3
    assert all(c.page_number == 3 for c in chunks)
    assert estimate_tokens("one two three four") >= 4
