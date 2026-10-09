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
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import structlog
from app.core.config import settings
from app.core.database import init_db
from app.api.health import router as health_router
from app.api.ingest import router as ingest_router
from app.api.query import router as query_router
from app.api.documents import router as documents_router
from app.api.chats import router as chats_router

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan handler: runs on startup and shutdown."""
    logger.info("Initializing Multimodal RAG Backend", app_name=settings.APP_NAME)
    try:
        # Initialize PostgreSQL pgvector extension and all tables
        await init_db()
        logger.info("Database, pgvector extension, and tables initialized successfully.")
    except Exception as e:
        logger.error(
            "Database initialization failed. Ensure docker-compose pgvector container is running.",
            error=str(e)
        )
    yield
    logger.info("Shutting down Multimodal RAG Backend")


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
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(health_router)
app.include_router(ingest_router)
app.include_router(query_router)
app.include_router(documents_router)
app.include_router(chats_router)


@app.get("/")
def root():
    return {
        "service": settings.APP_NAME,
        "docs_url": "/docs",
        "health_url": "/health",
        "description": "Multimodal RAG system for Documents and Images"
    }