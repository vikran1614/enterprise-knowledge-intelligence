"""CSV parser grouping rows into Markdown tables with preserved headers."""

import pandas as pd

from app.services.parsing.base import BaseParser, ParsedDocument, ParsedElement, rows_to_markdown_table


class CSVParser(BaseParser):
    """Parse CSV datasets into paginated row-group Markdown tables."""

    supported_extensions = (".csv",)
    rows_per_group: int = 20

    def parse(self, file_path: str) -> ParsedDocument:
        df = pd.read_csv(file_path, dtype=str).fillna("")
        headers = list(df.columns)
        elements: list[ParsedElement] = []

        if df.empty:
            return ParsedDocument(
                elements=[
                    ParsedElement(
                        page_number=1,
                        content=f"Empty CSV with columns: {', '.join(headers)}",
                        element_type="table",
                        section_heading="CSV Header",
                    )
                ],
                page_count=1,
            )

        page_idx = 0
        for start in range(0, len(df), self.rows_per_group):
            page_idx += 1
            chunk_df = df.iloc[start : start + self.rows_per_group]
            rows = [headers] + chunk_df.values.tolist()
            md = rows_to_markdown_table(rows)
            row_range = f"Rows {start + 1}-{min(start + self.rows_per_group, len(df))}"
            elements.append(
                ParsedElement(
                    page_number=page_idx,
                    content=md,
                    element_type="table",
                    section_heading=row_range,
                    metadata={"row_start": start + 1, "row_end": start + len(chunk_df)},
                )
            )

        return ParsedDocument(elements=elements, page_count=max(page_idx, 1), ocr_used=False)
