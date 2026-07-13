"""Application Configuration using Pydantic Settings."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, HttpUrl, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


API_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(API_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        enable_decoding=False,
    )

    # === APP ===
    APP_ENV: Literal["development", "testing", "staging", "production"] = "development"
    DEBUG: bool = True
    VERSION: str = "0.1.0"

    # === DATABASE ===
    DATABASE_URL: str = "postgresql+asyncpg://vie_history:vie_history_secret@localhost:12703/vie_history"
    SYNC_DATABASE_URL: str = "postgresql://vie_history:vie_history_secret@localhost:12703/vie_history"

    # === REDIS ===
    REDIS_URL: str = "redis://localhost:12704/0"

    # === QDRANT ===
    QDRANT_URL: str = "http://localhost:12705"
    QDRANT_COLLECTION: str = "historiai_chunks"
    QDRANT_VECTOR_SIZE: int = 384
    QDRANT_COLLECTION_PREFIX: str = "historiai_chunks"
    QDRANT_ACTIVE_ALIAS: str = "historiai_chunks__active"

    # === SECURITY ===
    SECRET_KEY: str = "change-me-in-production"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30 * 24 * 60  # 30 days
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    ALGORITHM: str = "HS256"

    # === CORS ===
    CORS_ORIGINS: list[str] = ["http://localhost:12702", "http://localhost:3000"]

    # === LLM ===
    LLM_PROVIDER: Literal["openai", "anthropic", "openrouter", "ollama", "gemini", "groq"] = "openai"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"

    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-4-20250514"

    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.2"

    # === EMBEDDING ===
    EMBEDDING_BACKEND: Literal["hashing", "sentence_transformers"] = "sentence_transformers"
    EMBEDDING_MODEL: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    EMBEDDING_MODEL_ID: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        min_length=1,
    )
    EMBEDDING_DIMENSION: int = Field(default=384, gt=0)
    EMBEDDING_NORMALIZE: bool = True
    EMBEDDING_VERSION: str = Field(default="v1", min_length=1)
    EMBEDDING_BATCH_SIZE: int = 32
    # Vietnamese-specific model (set to override the default)
    VIETNAMESE_EMBEDDING_MODEL: str = "AITeamVN/Vietnamese_Embedding_v2"
    VIETNAMESE_EMBEDDING_DIMENSION: int = 1024
    VIETNAMESE_EMBEDDING_BATCH_SIZE: int = 16
    # Vietnamese-specific cross-encoder reranker
    VIETNAMESE_RERANKER_MODEL: str = "AITeamVN/Vietnamese_Reranker"

    # === STORAGE ===
    STORAGE_PATH: Path = Path("./storage")
    MAX_UPLOAD_SIZE_MB: int = 50

    # === INGESTION ===
    FETCH_TIMEOUT_SECONDS: int = 30
    FETCH_MAX_RETRIES: int = 3
    MIN_CONTENT_LENGTH: int = 500
    MIN_BOILERPLATE_RATIO: float = 0.3
    CHUNK_SIZE_TOKENS: int = 350
    CHUNK_OVERLAP_TOKENS: int = 50
    CHUNK_MIN_TOKENS: int = 80
    CHUNK_MAX_TOKENS: int = 450
    ENABLE_WIKI_LLM_NORMALIZATION: bool = False

    SSRF_BLOCKED_RANGES: list[str] = [
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "127.0.0.0/8",
        "0.0.0.0/8",
        "169.254.0.0/16",
        "localhost",
    ]

    # === RQ WORKERS ===
    RQ_QUEUE_NAME: str = "ingest-queue"
    RQ_RESULT_TTL: int = 3600

    # === LOGGING ===
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    LOG_FORMAT: Literal["json", "text"] = "json"

    # === RATE LIMITING ===
    RATE_LIMIT_PER_MINUTE: int = Field(default=60, ge=1, le=10000)

    # === PIPELINE FEATURE FLAGS ===
    ENABLE_HYBRID: bool = True
    ENABLE_RERANKER: bool = True
    ENABLE_GRAPH: bool = True
    ENABLE_VERIFICATION: bool = True
    ENABLE_NLI_VERIFICATION: bool = False
    CITATION_VERIFICATION_TIMEOUT_SECONDS: float = Field(default=8.0, ge=1.0, le=60.0)
    ENABLE_DEEP_RESEARCH: bool = False
    ENABLE_GRAPH_TOOL: bool = False
    ENABLE_LLM_QUERY_REWRITE: bool = False  # Adaptive only, when grade Ambiguous after corrective
    ENABLE_CONVERSATION_GATEWAY: bool = True
    GATEWAY_LLM_TIMEOUT_SECONDS: float = Field(default=2.0, ge=0.5, le=10.0)
    ENABLE_RETRIEVAL_CACHE: bool = True
    RETRIEVAL_CACHE_TTL_SECONDS: int = Field(default=900, ge=60, le=86400)
    # Version stamps for cache invalidation (bump when corpus/prompts change)
    CORPUS_REVISION: str = "retrieval-data-plane-20260714"
    RETRIEVAL_VERSION: str = "hybrid-v1"
    PROMPT_VERSION: str = "compose-v1"
    AGENT_POLICY_VERSION: str = "adaptive-v2.1"

    # === WEB SEARCH FALLBACK ===
    ENABLE_WEB_SEARCH_FALLBACK: bool = False
    SEARXNG_BASE_URL: str = ""
    WEB_SEARCH_MAX_RESULTS: int = Field(default=4, ge=1, le=10)
    WEB_SEARCH_TIMEOUT_SECONDS: float = Field(default=6.0, ge=1.0, le=30.0)
    WEB_SEARCH_MIN_INTERNAL_SCORE: float = Field(default=0.25, ge=0.0, le=1.0)

    # === MEILISEARCH (BM25) ===
    MEILISEARCH_URL: str = "http://localhost:12707"
    MEILISEARCH_MASTER_KEY: str = "meili_master_key_secret"
    MEILISEARCH_INDEX: str = "historiai_chunks"

    # === NEO4J ===
    NEO4J_URL: str = "bolt://localhost:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "vie_history_neo4j_secret"

    # === LANGFUSE (LLM Observability) ===
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_HOST: str = "http://localhost:3001"
    LANGFUSE_ENABLED: bool = False

    # === SENTRY ===
    SENTRY_DSN: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1

    # === OPENTELEMETRY / OTLP ===
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""
    OTEL_EXPORTER_OTLP_TLS: bool = True

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v):
        """Parse CORS_ORIGINS from comma-separated string."""
        if isinstance(v, str):
            return [url.strip() for url in v.split(",") if url.strip()]
        return v

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if v == "change-me-in-production" and os.environ.get("APP_ENV") == "production":
            raise ValueError("SECRET_KEY must be changed in production")
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters")
        return v

    @field_validator("NEO4J_PASSWORD")
    @classmethod
    def validate_neo4j_password(cls, v: str) -> str:
        if v == "vie_history_neo4j_secret" and os.environ.get("APP_ENV") == "production":
            raise ValueError("Default Neo4j password must be changed in production")
        return v

    @field_validator("DATABASE_URL", "REDIS_URL", "QDRANT_URL", "MEILISEARCH_URL", "SEARXNG_BASE_URL")
    @classmethod
    def validate_urls(cls, v: str) -> str:
        if v and not v.startswith(("http://", "https://", "postgresql://", "postgresql+asyncpg://", "redis://", "bolt://")):
            raise ValueError(f"Invalid URL format: {v[:50]}...")
        return v

    @field_validator("SSRF_BLOCKED_RANGES", mode="before")
    @classmethod
    def parse_blocked_ranges(cls, v):
        """Parse SSRF_BLOCKED_RANGES from comma-separated string."""
        if isinstance(v, str):
            return [ip.strip() for ip in v.split(",") if ip.strip()]
        return v

    @model_validator(mode="after")
    def validate_embedding_runtime(self) -> "Settings":
        """Reject test-only hashing and normalize the legacy model setting."""
        if "EMBEDDING_MODEL_ID" not in self.model_fields_set and "EMBEDDING_MODEL" in self.model_fields_set:
            self.EMBEDDING_MODEL_ID = self.EMBEDDING_MODEL
        self.EMBEDDING_MODEL = self.EMBEDDING_MODEL_ID

        if self.APP_ENV != "testing" and self.EMBEDDING_BACKEND == "hashing":
            raise ValueError(
                "Hashing embeddings are test-only and cannot be used outside APP_ENV=testing."
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    def get_llm_config(self) -> dict:
        """Get LLM configuration based on provider."""
        configs = {
            "openai": {
                "api_key": self.OPENAI_API_KEY,
                "model": self.OPENAI_MODEL,
                "base_url": self.OPENAI_BASE_URL,
            },
            "anthropic": {
                "api_key": self.ANTHROPIC_API_KEY,
                "model": self.ANTHROPIC_MODEL,
            },
            "openrouter": {
                "api_key": self.OPENROUTER_API_KEY,
                "base_url": self.OPENROUTER_BASE_URL,
            },
            "ollama": {
                "base_url": self.OLLAMA_BASE_URL,
                "model": self.OLLAMA_MODEL,
            },
            "gemini": {
                "api_key": os.environ.get("GEMINI_API_KEY", ""),
                "model": "gemini-2.0-flash",
            },
            "groq": {
                "api_key": os.environ.get("GROQ_API_KEY", ""),
                "base_url": "https://api.groq.com/openai/v1",
                "model": "llama-3.3-70b-versatile",
            },
        }
        return configs.get(self.LLM_PROVIDER, {})


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# === SHARED INSTANCE ===
settings = get_settings()
