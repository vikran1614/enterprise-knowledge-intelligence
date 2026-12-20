# Contributing Guide

Thank you for contributing to the **Enterprise Knowledge Intelligence & Document Automation System**.

## Workflow
1. Fork or branch from `main` using descriptive names (`feat/...`, `fix/...`, `docs/...`).
2. Never commit real API keys, `.env` files, or secrets.
3. Run backend linting and tests:
   - `ruff check app tests`
   - `pytest --cov=app/core --cov=app/services`
4. Run frontend build and tests:
   - `npm run build`
   - `npm test`
5. Ensure GitHub Actions CI passes before merging.
6. Update `CHANGELOG.md` for user-visible changes.
