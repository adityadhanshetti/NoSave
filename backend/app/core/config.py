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

    # Embedded SQLite database (single local file; no Docker / database server required)
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/nosave.db"

    # Models. Leave empty/0 to auto-select from detected RAM (see app/core/hardware.py).
    # PROFILE can force a tier: light | standard | performance | workstation
    PROFILE: str = ""
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_EMBED_MODEL: str = ""
    OLLAMA_CHAT_MODEL: str = ""

    # Similarity Threshold for RAG routing
    SIMILARITY_THRESHOLD: float = 0.40  # Meaningful relevance cutoff to avoid false grounding

    # Context Window & Compaction (0 = take from hardware profile)
    CONTEXT_WINDOW_SIZE: int = 0
    COMPACTION_THRESHOLD_RATIO: float = 1.0  # Compact only when the whole context window is used

    # Ingestion & Permanent Storage
    UPLOAD_DIR: str = "./data/uploads"
    MAX_FILE_SIZE_MB: int = 50
    ALLOWED_UPLOAD_EXTENSIONS: str = (
        ".pdf,.docx,.doc,.pptx,.txt,.md,.html,"
        ".xlsx,.xls,.xlsm,.xlsb,.csv,.tsv"
    )
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 150
    TOP_K_RETRIEVAL: int = 0  # 0 = take from hardware profile

    # Temporary Chat (Ephemeral / Zero-Trace Isolation)
    TEMP_SESSIONS_DIR: str = "./data/temp_sessions"
    TEMPORARY_SESSION_TTL_MINUTES: int = 30
    TEMPORARY_CLEANUP_INTERVAL_SECONDS: int = 60

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


def _load_settings() -> Settings:
    from app.core.hardware import select_profile
    s = Settings()
    profile = select_profile(force=s.PROFILE)
    s.OLLAMA_CHAT_MODEL = s.OLLAMA_CHAT_MODEL or profile.chat_model
    s.OLLAMA_EMBED_MODEL = s.OLLAMA_EMBED_MODEL or profile.embed_model
    s.CONTEXT_WINDOW_SIZE = s.CONTEXT_WINDOW_SIZE or profile.context_window
    s.TOP_K_RETRIEVAL = s.TOP_K_RETRIEVAL or profile.top_k
    return s


settings = _load_settings()
