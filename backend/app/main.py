"""FastAPI application entrypoint for Enterprise Knowledge Intelligence."""

import time
from collections import defaultdict
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import admin, audit, auth, automation, chat, documents, evaluation, workflows
from app.config import get_settings
from app.database import check_db_health

settings = get_settings()

# Lightweight sliding-window rate limiter (Redis upgrade path in production)
_rate_buckets: dict[str, list[float]] = defaultdict(list)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Startup/shutdown lifecycle hook."""
    settings.ensure_dirs()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "A Permission-Aware, Evidence-Verified Retrieval-Augmented Generation "
        "Architecture for Organizational Knowledge Management."
    ),
    version="1.0.0",
    docs_url="/docs",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rate_limit_and_security_headers(request: Request, call_next) -> Response:
    """Apply security headers and per-client rate limiting."""
    client_ip = request.client.host if request.client else "unknown"
    path = request.url.path
    if path.startswith(settings.API_PREFIX) and not path.endswith("/health"):
        now = time.monotonic()
        window = _rate_buckets[client_ip]
        _rate_buckets[client_ip] = [t for t in window if now - t < 60.0]
        if len(_rate_buckets[client_ip]) >= settings.RATE_LIMIT_PER_MINUTE:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Try again shortly."})
        _rate_buckets[client_ip].append(now)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


# Register API routers
for router in (
    auth.router,
    documents.router,
    chat.router,
    automation.router,
    workflows.router,
    audit.router,
    admin.router,
    evaluation.router,
):
    app.include_router(router, prefix=settings.API_PREFIX)


@app.get(f"{settings.API_PREFIX}/health", tags=["Health"])
def health_check() -> dict:
    """Verify API, PostgreSQL, and pgvector extension readiness."""
    db_status = check_db_health()
    return {
        "status": "ok" if db_status.get("status") == "ok" else "degraded",
        "service": settings.APP_NAME,
        "version": "1.0.0",
        "database": db_status,
        "embedding_provider": settings.EMBEDDING_PROVIDER,
        "llm_provider": settings.LLM_PROVIDER,
        "reranker_enabled": settings.RERANKER_ENABLED,
    }


@app.get("/", tags=["Health"])
def root() -> dict:
    """Root welcome route."""
    return {
        "service": settings.APP_NAME,
        "docs": "/docs",
        "health": f"{settings.API_PREFIX}/health",
    }
