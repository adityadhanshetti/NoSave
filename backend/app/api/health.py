from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.database import get_db
from app.providers.ollama_provider import ollama_provider
from app.core.config import settings

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    """Health check verifying database connection, pgvector extension, and Ollama status."""
    db_status = "unhealthy"
    pgvector_installed = False

    try:
        result = await db.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector';"))
        row = result.scalar_one_or_none()
        db_status = "connected"
        pgvector_installed = (row == "vector")
    except Exception as e:
        db_status = f"error: {str(e)}"

    ollama_health = await ollama_provider.check_health()

    return {
        "status": "healthy" if db_status == "connected" else "degraded",
        "service": settings.APP_NAME,
        "database": {
            "status": db_status,
            "pgvector_extension": pgvector_installed
        },
        "ollama": ollama_health,
        "configured_models": {
            "embedding": settings.OLLAMA_EMBED_MODEL,
            "slm": settings.OLLAMA_CHAT_MODEL,
            "vision": settings.OLLAMA_VL_MODEL
        }
    }
