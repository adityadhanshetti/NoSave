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

    # Embedded SQLite database (single local file; no Docker / database server required).
    # A legacy PostgreSQL URL left over in an old .env is ignored (see _load_settings).
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/nosave.db"

    # ---- LLM routing: Colibri first, Ollama as automatic fallback --------------------------
    # Colibri (github.com/JustVugg/colibri) exposes an OpenAI-compatible API via `coli serve`.
    COLIBRI_ENABLED: bool = False   # on hold: Ollama is the default engine; set true to try Colibri first
    COLIBRI_BASE_URL: str = "http://127.0.0.1:8100/v1"   # set to wherever `coli serve` listens
    COLIBRI_MODEL: str = ""            # empty = first model reported by /v1/models
    COLIBRI_API_KEY: str = ""          # optional Bearer token
    COLIBRI_CONNECT_TIMEOUT: float = 3.0
    COLIBRI_READ_TIMEOUT: float = 120.0
    REASONING_HOLD_CHARS: int = 4000   # hold Colibri output this long while waiting for the end of its reasoning
    COLIBRI_COOLDOWN_SECONDS: int = 30  # after a failure, skip Colibri for this long

    # Anything that is not loopback "leaves the machine". Remote LLM endpoints are refused unless
    # explicitly allowed, and then every prompt is PII-redacted first.
    ALLOW_REMOTE_LLM: bool = False

    # ---- PII protection (applies to everything that leaves the machine) ---------------------
    PII_ENABLED: bool = True

    # ---- Web search (optional; queries are PII-scrubbed before they leave the machine) ------
    WEB_SEARCH_ENABLED: bool = True
    WEB_SEARCH_AUTO: bool = False       # True: search the web automatically for time-sensitive questions
    TAVILY_API_KEY: str = ""            # https://tavily.com ; best quality, needs a key
    SEARXNG_URL: str = ""               # optional self-hosted SearXNG, e.g. http://127.0.0.1:8888
    WEB_FALLBACK_DUCKDUCKGO: bool = True  # keyless best-effort fallback
    WEB_MAX_RESULTS: int = 5
    WEB_TIMEOUT_SECONDS: float = 8.0
    WEB_CACHE_TTL_SECONDS: int = 600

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
    if s.DATABASE_URL.lower().startswith("postgres"):
        # Old installs had PostgreSQL+pgvector; the app now uses embedded SQLite.
        s.DATABASE_URL = "sqlite+aiosqlite:///./data/nosave.db"
    profile = select_profile(force=s.PROFILE)
    s.OLLAMA_CHAT_MODEL = s.OLLAMA_CHAT_MODEL or profile.chat_model
    s.OLLAMA_EMBED_MODEL = s.OLLAMA_EMBED_MODEL or profile.embed_model
    s.CONTEXT_WINDOW_SIZE = s.CONTEXT_WINDOW_SIZE or profile.context_window
    s.TOP_K_RETRIEVAL = s.TOP_K_RETRIEVAL or profile.top_k
    return s


settings = _load_settings()
