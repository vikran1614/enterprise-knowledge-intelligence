"""Parser registry dispatching uploaded files to the appropriate layout-aware parser."""

from pathlib import Path

from app.services.parsing.base import BaseParser, ParsedDocument
from app.services.parsing.csv_parser import CSVParser
from app.services.parsing.docx_parser import DOCXParser
from app.services.parsing.pdf_parser import PDFParser
from app.services.parsing.pptx_parser import PPTXParser
from app.services.parsing.txt_parser import TXTParser

_PARSERS: list[BaseParser] = [
    PDFParser(),
    DOCXParser(),
    PPTXParser(),
    CSVParser(),
    TXTParser(),
]

_REGISTRY: dict[str, BaseParser] = {
    ext: parser for parser in _PARSERS for ext in parser.supported_extensions
}


def register_parser(parser: BaseParser) -> None:
    """Register a custom parser plugin (extensibility hook)."""
    for ext in parser.supported_extensions:
        _REGISTRY[ext.lower()] = parser


def get_parser(file_path: str) -> BaseParser:
    """Look up parser by file extension."""
    ext = Path(file_path).suffix.lower()
    parser = _REGISTRY.get(ext)
    if not parser:
        raise ValueError(f"No parser registered for file extension '{ext}'.")
    return parser


def parse_file(file_path: str) -> ParsedDocument:
    """Parse a document file into structured page-aware elements."""
    return get_parser(file_path).parse(file_path)
