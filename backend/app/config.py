"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized typed settings via Pydantic v2 Settings."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Application
    APP_NAME: str = "Enterprise Knowledge Intelligence"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_PREFIX: str = "/api"
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000"

    # Security / JWT
    JWT_SECRET_KEY: str = "dev-local-secret-change-in-production-min-32-chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    RATE_LIMIT_PER_MINUTE: int = 120

    # Database & Redis
    DATABASE_URL: str = "postgresql+psycopg://eki_user:eki_password@db:5432/eki_db"
    REDIS_URL: str = "redis://redis:6379/0"

    # Storage & Data Paths
    UPLOAD_DIR: str = str(BASE_DIR / "uploads")
    SAMPLE_CORPUS_DIR: str = str(BASE_DIR / "data" / "sample_corpus")
    BENCHMARK_PATH: str = str(BASE_DIR / "data" / "benchmark.json")
    EVAL_RESULTS_DIR: str = str(BASE_DIR / "data" / "eval_results")
    MAX_UPLOAD_SIZE_MB: int = 25
    DEMO_SEED_PASSWORD: str = "DemoPass123!"

    # Embeddings
    EMBEDDING_PROVIDER: Literal["local", "gemini", "openai", "hash"] = "local"
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    EMBEDDING_DIM: int = 384

    # Reranker
    RERANKER_ENABLED: bool = True
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # LLM
    LLM_PROVIDER: Literal["extractive", "gemini", "openai", "anthropic"] = "extractive"
    LLM_MODEL: str = "gemini-2.0-flash"

    # Optional Cloud Keys
    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    # Retrieval
    DEFAULT_RETRIEVAL_MODE: Literal["dense_only", "bm25_only", "hybrid", "hybrid_rerank"] = "hybrid_rerank"
    DENSE_TOP_K: int = 30
    BM25_TOP_K: int = 30
    RERANK_TOP_K: int = 6
    RRF_K: int = 60
    QUERY_REWRITE_ENABLED: bool = False

    # Chunking
    CHUNK_TARGET_TOKENS: int = 400
    CHUNK_OVERLAP_TOKENS: int = 50
    CHUNK_MIN_TOKENS: int = 60
    OCR_TEXT_THRESHOLD: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        """Maximum upload size in bytes."""
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    def ensure_dirs(self) -> None:
        """Ensure runtime directories exist."""
        for p in (self.UPLOAD_DIR, self.EVAL_RESULTS_DIR):
            Path(p).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
