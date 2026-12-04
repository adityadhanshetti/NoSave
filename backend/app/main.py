import os

# Enforce 100% offline, local-first operation (zero network requests to Hugging Face Hub)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"

from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from app.core.security import require_api_key
from fastapi.middleware.cors import CORSMiddleware
import structlog
from app.core.config import settings
from app.core.database import init_db
import asyncio
from app.api.health import router as health_router
from app.api.ingest import router as ingest_router
from app.api.query import router as query_router
from app.api.documents import router as documents_router
from app.api.chats import router as chats_router
from app.api.temporary_chat import router as temporary_chat_router
from app.temporary.manager import temporary_session_manager

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan handler: runs on startup and shutdown."""
    logger.info("Initializing Multimodal RAG Backend", app_name=settings.APP_NAME)
    
    # 1. Startup: purge any orphaned temporary directories from previous abrupt crashes
    orphaned_count = temporary_session_manager.cleanup_orphaned_directories()
    if orphaned_count > 0:
        logger.info("Startup cleanup: purged leftover temporary session directories", count=orphaned_count)

    # 2. Startup: Initialize PostgreSQL pgvector extension and all tables
    try:
        await init_db()
        logger.info("Database, pgvector extension, and tables initialized successfully.")
    except Exception as e:
        logger.error(
            "Database initialization failed. Ensure docker-compose pgvector container is running.",
            error=str(e)
        )

    # 3. Startup: Launch background worker to periodically clean abandoned/expired temporary sessions
    async def periodic_temp_cleanup():
        while True:
            try:
                await asyncio.sleep(settings.TEMPORARY_CLEANUP_INTERVAL_SECONDS)
                expired_count = await temporary_session_manager.cleanup_expired_sessions()
                if expired_count > 0:
                    logger.info("Periodic cleanup: purged expired temporary chat sessions", count=expired_count)
            except asyncio.CancelledError:
                break
            except Exception as err:
                logger.error("Error in periodic temporary cleanup worker", error=str(err))

    cleanup_task = asyncio.create_task(periodic_temp_cleanup())

    yield

    # 4. Shutdown: cancel background worker and burn all active temporary data
    logger.info("Shutting down Multimodal RAG Backend")
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass
    temporary_session_manager.cleanup_all()


app = FastAPI(
    title="Multimodal RAG API",
    description=(
        "Production backend for Multimodal Retrieval-Augmented Generation across Documents and Images. "
        "Powered 100% locally by Ollama (qwen3-embedding:4b, qwen3:4b, qwen3-vl:4b), Docling, and Dockerized pgvector."
    ),
    version="1.0.0",
    lifespan=lifespan
)

# Enable CORS for local UI and frontend clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Session-Token", "X-API-Key"],
)

# Register routes (API routes enforce the optional API key; /health and / stay open)
app.include_router(health_router)
_protected = [Depends(require_api_key)]
app.include_router(ingest_router, dependencies=_protected)
app.include_router(query_router, dependencies=_protected)
app.include_router(documents_router, dependencies=_protected)
app.include_router(chats_router, dependencies=_protected)
app.include_router(temporary_chat_router, dependencies=_protected)


@app.get("/")
def root():
    return {
        "service": settings.APP_NAME,
        "docs_url": "/docs",
        "health_url": "/health",
        "description": "Multimodal RAG system for Documents and Images"
    }