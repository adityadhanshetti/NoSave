import os

# Enforce 100% offline, local-first operation (zero network requests to Hugging Face Hub)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    # Local-First / Offline flags
    HF_HUB_OFFLINE: str = "1"
    TRANSFORMERS_OFFLINE: str = "1"
    HF_HUB_DISABLE_TELEMETRY: str = "1"

    # Application
    APP_NAME: str = "Multimodal-RAG-Backend"
    APP_ENV: str = "development"
    DEBUG: bool = False
    HOST: str = "127.0.0.1"  # Local-first: bind to loopback; set HOST=0.0.0.0 explicitly (e.g. in Docker)
    PORT: int = 8000

    # CORS: comma-separated list of allowed origins (no wildcard with credentials)
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Optional shared API key. When set, every /api/* request must send header X-API-Key.
    API_KEY: str = ""

    # PostgreSQL & pgvector
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5433/multimodal_rag"
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "multimodal_rag"
    POSTGRES_PORT: int = 5433

    # Ollama Models
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_EMBED_MODEL: str = "qwen3-embedding:4b"
    OLLAMA_CHAT_MODEL: str = "qwen3:4b"
    OLLAMA_VL_MODEL: str = "qwen3-vl:4b"
    EMBEDDING_DIMENSION: int = 2560

    # Similarity Threshold for RAG routing
    SIMILARITY_THRESHOLD: float = 0.40  # Meaningful relevance cutoff to avoid false grounding

    # Context Window & Compaction
    CONTEXT_WINDOW_SIZE: int = 16384  
    COMPACTION_THRESHOLD_RATIO: float = 1.0  # Trigger compaction ONLY when the full context window of the model is met (8192 tokens)

    # Ingestion & Permanent Storage
    UPLOAD_DIR: str = "./data/uploads"
    MAX_FILE_SIZE_MB: int = 50
    ALLOWED_UPLOAD_EXTENSIONS: str = (
        ".pdf,.docx,.doc,.pptx,.txt,.md,.html,"
        ".xlsx,.xls,.xlsm,.xlsb,.csv,.tsv,"
        ".png,.jpg,.jpeg,.webp,.bmp,.gif,.tiff"
    )
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 150
    TOP_K_RETRIEVAL: int = 10

    # Temporary Chat (Ephemeral / Zero-Trace Isolation)
    TEMP_SESSIONS_DIR: str = "./data/temp_sessions"
    TEMPORARY_SESSION_TTL_MINUTES: int = 30
    TEMPORARY_CLEANUP_INTERVAL_SECONDS: int = 60

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


settings = Settings()
