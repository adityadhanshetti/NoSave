from typing import List, Dict, Any
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
import structlog
from app.core.database import get_db
from app.ingestion.service import ingestion_service

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/ingest", tags=["Ingestion"])


@router.post("/file", status_code=status.HTTP_201_CREATED)
async def ingest_single_file(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db)
) -> Dict[str, Any]:
    """Ingest a single document (PDF/DOCX/TXT/MD) or image (PNG/JPG/WEBP) file.
    Extracts multimodal features, computes embeddings via qwen3-embedding:4b,
    and indexes into PostgreSQL pgvector.
    """
    try:
        result = await ingestion_service.ingest_file(upload_file=file, db=db)
        return {
            "success": True,
            "message": f"Successfully indexed {file.filename}",
            "data": result
        }
    except Exception as e:
        logger.error("API file ingestion error", error=str(e), filename=file.filename)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ingestion failed: {str(e)}"
        )


@router.post("/batch", status_code=status.HTTP_201_CREATED)
async def ingest_batch_files(
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db)
) -> Dict[str, Any]:
    """Ingest multiple multimodal files in batch."""
    results = []
    errors = []

    for file in files:
        try:
            res = await ingestion_service.ingest_file(upload_file=file, db=db)
            results.append(res)
        except Exception as e:
            errors.append({"filename": file.filename, "error": str(e)})

    return {
        "success": len(errors) == 0,
        "processed_count": len(results),
        "failed_count": len(errors),
        "results": results,
        "errors": errors
    }
