from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.database import get_db
from app.core.hardware import describe
from app.providers.ollama_provider import ollama_provider
from app.core.config import settings

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    """Health check: embedded database, Ollama status, installed models and detected hardware profile."""
    db_status = "unhealthy"
    try:
        await db.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        db_status = "error"

    ollama_health = await ollama_provider.check_health()
    info = describe()

    return {
        "status": "healthy" if db_status == "connected" else "degraded",
        "service": settings.APP_NAME,
        "database": {"status": db_status, "engine": "sqlite"},
        "ollama": ollama_health,
        "configured_models": {
            "embedding": settings.OLLAMA_EMBED_MODEL,
            "slm": settings.OLLAMA_CHAT_MODEL
        },
        "hardware": info["hardware"],
        "profile": info["profile"],
    }
