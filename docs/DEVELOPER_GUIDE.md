# Developer Guide

## 1. Local Development Setup

```bash
cp .env.example .env
docker compose up -d --build
docker compose exec backend python -m app.scripts.seed
```

Services:
- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- PostgreSQL 16 + pgvector: `localhost:5432`
- Redis 7: `localhost:6379`

## 2. Adding a New File Parser

1. Create a new file in `backend/app/services/parsing/my_parser.py` subclassing `BaseParser`:

```python
from app.services.parsing.base import BaseParser, ParsedDocument, ParsedElement

class MyFormatParser(BaseParser):
    supported_extensions = (".xyz",)

    def parse(self, file_path: str) -> ParsedDocument:
        return ParsedDocument(
            elements=[ParsedElement(page_number=1, content="...", element_type="text", section_heading="Intro")],
            page_count=1,
        )
```

2. Register it in `backend/app/services/parsing/registry.py` (`_PARSERS` list) or call `register_parser(MyFormatParser())` at startup.
3. Add the extension + magic-byte sniffing rule to `ALLOWED_EXTENSIONS` and `sniff_and_validate_file()` in `backend/app/core/security.py`.

## 3. Swapping the LLM or Embedding Provider

Set environment variables in `.env` (no code changes needed):

- **Embeddings (`EMBEDDING_PROVIDER`):** `local` (`all-MiniLM-L6-v2`, 384-dim, default), `gemini` (`text-embedding-004`), `openai` (`text-embedding-3-small`), or `hash` (CI/tests).
  Both cloud providers request `EMBEDDING_DIM=384` so they remain compatible with the existing pgvector column!
- **LLM (`LLM_PROVIDER`):** `extractive` (zero-key local grounded synthesizer, default), `gemini` (`gemini-2.0-flash`), `openai` (`gpt-4o-mini`), or `anthropic` (`claude-3-5-sonnet-latest`).

## 4. Running Tests & Linting

```bash
# Backend
docker compose exec backend ruff check app tests
docker compose exec backend pytest --cov=app/core --cov=app/services --cov-report=term-missing

# Evaluation benchmark (generates CSV, JSON, and 4 PNG charts)
docker compose exec backend python -m app.scripts.run_evaluation

# Frontend (using node container or local Node 20)
cd frontend && npm install && npm run build && npm test
```
